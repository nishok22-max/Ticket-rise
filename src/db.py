"""Optional Postgres storage for triaged tickets.

Design rule: the database is a SIDE-LOG, never on the critical path. If
DATABASE_URL is unset, or Postgres is unreachable, or a write fails, the API
must keep answering predictions. Storage failures are logged and swallowed --
they never propagate to /predict.

Local Postgres only (a container in docker-compose). No cloud, no keys to
configure, wiped by `docker compose down -v` so reproducibility holds.
"""

import os
import threading
import time

try:
    import psycopg2
    from psycopg2.extras import RealDictCursor
except Exception:  # pragma: no cover - lib missing in a bare venv
    psycopg2 = None

_LOCK = threading.Lock()
_state = {"conn": None, "enabled": False, "error": None}

DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()

_CREATE = """
CREATE TABLE IF NOT EXISTS tickets (
    id          SERIAL PRIMARY KEY,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    text        TEXT NOT NULL,
    queue       TEXT,
    priority    TEXT,
    confidence  REAL,
    review      BOOLEAN NOT NULL DEFAULT false
);
"""


def _connect():
    return psycopg2.connect(DATABASE_URL, connect_timeout=3)


def init(retries=30, delay=2.0):
    """Connect and ensure the table exists. Safe to call when DB is not wanted.

    Retries patiently (~60s) because at cold boot the compose DNS entry for the
    `db` host can take a few seconds to resolve even after Postgres is healthy.
    Runs in a background thread, so a long window blocks nothing. Returns True
    if storage is live, False if disabled (which is fine -- predictions work).
    """
    if not DATABASE_URL or psycopg2 is None:
        print("[db] DATABASE_URL not set - storage disabled (predictions still work)",
              flush=True)
        return False
    for attempt in range(1, retries + 1):
        try:
            conn = _connect()
            conn.autocommit = True
            with conn.cursor() as cur:
                cur.execute(_CREATE)
            _state.update(conn=conn, enabled=True, error=None)
            print("[db] connected, tickets table ready", flush=True)
            return True
        except Exception as exc:  # noqa: BLE001
            _state["error"] = str(exc)
            if attempt < retries:
                time.sleep(delay)
    print(f"[db] could not connect after {retries} tries "
          f"({_state['error']}) - storage disabled, predictions still work",
          flush=True)
    return False


def enabled():
    return _state["enabled"]


def log_ticket(text, queue, priority, confidence, review):
    """Insert one triaged ticket. Never raises; failure just disables storage."""
    if not _state["enabled"]:
        return
    try:
        with _LOCK, _state["conn"].cursor() as cur:
            cur.execute(
                "INSERT INTO tickets (text, queue, priority, confidence, review) "
                "VALUES (%s, %s, %s, %s, %s)",
                (text[:10000], queue, priority, confidence, bool(review)),
            )
    except Exception as exc:  # noqa: BLE001 - DB must never break /predict
        _state["error"] = str(exc)
        print(f"[db] write failed, disabling storage: {exc}", flush=True)
        _state["enabled"] = False


def recent(limit=20):
    """Return the most recent tickets for the demo / GET /tickets."""
    if not _state["enabled"]:
        return []
    try:
        with _LOCK, _state["conn"].cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                "SELECT id, created_at, text, queue, priority, confidence, review "
                "FROM tickets ORDER BY id DESC LIMIT %s",
                (int(limit),),
            )
            rows = cur.fetchall()
        for r in rows:
            r["created_at"] = r["created_at"].isoformat()
            r["text"] = (r["text"] or "")[:200]
        return rows
    except Exception as exc:  # noqa: BLE001
        _state["error"] = str(exc)
        return []


def count():
    if not _state["enabled"]:
        return 0
    try:
        with _LOCK, _state["conn"].cursor() as cur:
            cur.execute("SELECT count(*) FROM tickets")
            return int(cur.fetchone()[0])
    except Exception:  # noqa: BLE001
        return 0
