"""SQLite storage: append-only events and evidence, plus one snapshot per plan version.

Why this exists (decisions C1, C2, B6, B8):
- History must never be overwritten. Events and evidence are only ever INSERTed.
- Each plan version is a snapshot that points to the event that caused it, so
  "why did my plan change?" is one lookup (events say why, snapshots say what).
- The same DB also holds the LLM token log and the LLM response cache, so everything
  is in one inspectable file. Rejected alternative: one JSON file overwritten each time
  (it destroys the evidence trail).
Timestamps live in their own columns, never inside the plan JSON (so fingerprints stay stable).
"""
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_DB = Path(__file__).resolve().parent.parent / "state" / "buddy.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS event (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,
    payload TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS evidence (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_seq INTEGER NOT NULL REFERENCES event(seq),
    skill TEXT NOT NULL,
    source TEXT NOT NULL CHECK (source IN ('graded', 'tested', 'self_declared')),
    score REAL NOT NULL CHECK (score BETWEEN 0 AND 100),
    ref TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS version (
    version INTEGER PRIMARY KEY,
    event_seq INTEGER NOT NULL REFERENCES event(seq),
    profile TEXT NOT NULL,
    plan TEXT NOT NULL,
    fingerprint TEXT NOT NULL,
    diff TEXT NOT NULL,
    message TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS llm_call (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    model TEXT NOT NULL,
    prompt_tokens INTEGER NOT NULL,
    completion_tokens INTEGER NOT NULL,
    total_tokens INTEGER NOT NULL,
    estimated INTEGER NOT NULL,
    latency_ms INTEGER NOT NULL,
    attempts INTEGER NOT NULL,
    cache_hit INTEGER NOT NULL,
    outcome TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS llm_cache (
    key TEXT PRIMARY KEY,
    response TEXT NOT NULL,
    prompt_tokens INTEGER NOT NULL,
    completion_tokens INTEGER NOT NULL,
    created_at TEXT NOT NULL
);
"""


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Store:
    def __init__(self, path=DEFAULT_DB):
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path), check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)

    def reset(self):
        """Wipe the student's history (used by `demo` and `reset`). The LLM cache is kept."""
        for table in ("version", "evidence", "event", "llm_call"):
            self.db.execute(f"DELETE FROM {table}")
        self.db.execute("DELETE FROM sqlite_sequence WHERE name IN ('event', 'evidence', 'llm_call')")
        self.db.commit()

    # --- events and evidence (append-only) ---
    def add_event(self, kind, payload):
        cur = self.db.execute("INSERT INTO event (kind, payload, created_at) VALUES (?, ?, ?)",
                              (kind, json.dumps(payload, sort_keys=True), now()))
        self.db.commit()
        return cur.lastrowid

    def add_evidence(self, event_seq, items):
        self.db.executemany(
            "INSERT INTO evidence (event_seq, skill, source, score, ref, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            [(event_seq, e["skill"], e["source"], e["score"], e["ref"], now()) for e in items])
        self.db.commit()

    def all_evidence(self):
        rows = self.db.execute("SELECT skill, source, score, ref FROM evidence ORDER BY id").fetchall()
        return [dict(r) for r in rows]

    def events(self):
        rows = self.db.execute("SELECT seq, kind, payload, created_at FROM event ORDER BY seq").fetchall()
        return [{**dict(r), "payload": json.loads(r["payload"])} for r in rows]

    # --- plan versions (one snapshot per change) ---
    def save_version(self, event_seq, profile, plan, fingerprint, diff, message):
        latest = self.latest_version()
        number = 1 if latest is None else latest["version"] + 1
        self.db.execute(
            "INSERT INTO version (version, event_seq, profile, plan, fingerprint, diff, message, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (number, event_seq, json.dumps(profile, sort_keys=True), json.dumps(plan, sort_keys=True),
             fingerprint, json.dumps(diff), message, now()))
        self.db.commit()
        return number

    def _version_row(self, row):
        if row is None:
            return None
        d = dict(row)
        for key in ("profile", "plan", "diff"):
            d[key] = json.loads(d[key])
        return d

    def latest_version(self):
        return self._version_row(self.db.execute("SELECT * FROM version ORDER BY version DESC LIMIT 1").fetchone())

    def get_version(self, number):
        return self._version_row(self.db.execute("SELECT * FROM version WHERE version = ?", (number,)).fetchone())

    def versions(self):
        rows = self.db.execute(
            "SELECT v.*, e.kind AS event_kind, e.payload AS event_payload FROM version v "
            "JOIN event e ON e.seq = v.event_seq ORDER BY v.version").fetchall()
        out = []
        for r in rows:
            d = self._version_row(r)
            d["event_payload"] = json.loads(d["event_payload"])
            out.append(d)
        return out

    # --- LLM token log and cache ---
    def log_llm_call(self, rec):
        self.db.execute(
            "INSERT INTO llm_call (name, model, prompt_tokens, completion_tokens, total_tokens, estimated, latency_ms, "
            "attempts, cache_hit, outcome, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (rec["name"], rec["model"], rec["prompt_tokens"], rec["completion_tokens"],
             rec["prompt_tokens"] + rec["completion_tokens"], int(rec["estimated"]), rec["latency_ms"],
             rec["attempts"], int(rec["cache_hit"]), rec["outcome"], now()))
        self.db.commit()

    def llm_calls(self):
        return [dict(r) for r in self.db.execute("SELECT * FROM llm_call ORDER BY id").fetchall()]

    def token_summary(self):
        """Average tokens per call type: the 'tokens per call' line in the write-up comes from here."""
        rows = self.db.execute(
            "SELECT name, COUNT(*) AS calls, ROUND(AVG(prompt_tokens)) AS avg_prompt, "
            "ROUND(AVG(completion_tokens)) AS avg_completion, ROUND(AVG(total_tokens)) AS avg_total, "
            "SUM(cache_hit) AS cache_hits, SUM(outcome != 'ok') AS fallbacks, MAX(estimated) AS any_estimated "
            "FROM llm_call GROUP BY name ORDER BY name").fetchall()
        return [dict(r) for r in rows]

    def cache_get(self, key):
        row = self.db.execute("SELECT * FROM llm_cache WHERE key = ?", (key,)).fetchone()
        return dict(row) if row else None

    def cache_put(self, key, response, prompt_tokens, completion_tokens):
        self.db.execute("INSERT OR REPLACE INTO llm_cache (key, response, prompt_tokens, completion_tokens, created_at) "
                        "VALUES (?, ?, ?, ?, ?)", (key, response, prompt_tokens, completion_tokens, now()))
        self.db.commit()
