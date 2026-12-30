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
    review      BOOLEAN NOT NULL DEFAULT false,
    final_queue TEXT,
    final_priority TEXT,
    reviewed_at TIMESTAMPTZ
);
"""

_ADD_REVIEW_COLUMNS = (
    "ALTER TABLE tickets ADD COLUMN IF NOT EXISTS final_queue TEXT",
    "ALTER TABLE tickets ADD COLUMN IF NOT EXISTS final_priority TEXT",
    "ALTER TABLE tickets ADD COLUMN IF NOT EXISTS reviewed_at TIMESTAMPTZ",
)


class StorageUnavailable(Exception):
    """Raised when an operation requiring ticket storage cannot be completed."""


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
                for statement in _ADD_REVIEW_COLUMNS:
                    cur.execute(statement)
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
    """Insert one triaged ticket and return its ID; failure remains best-effort."""
    if not _state["enabled"]:
        return None
    try:
        with _LOCK, _state["conn"].cursor() as cur:
            cur.execute(
                "INSERT INTO tickets (text, queue, priority, confidence, review) "
                "VALUES (%s, %s, %s, %s, %s) RETURNING id",
                (text[:10000], queue, priority, confidence, bool(review)),
            )
            return cur.fetchone()[0]
    except Exception as exc:  # noqa: BLE001 - DB must never break /predict
        _state["error"] = str(exc)
        print(f"[db] write failed, disabling storage: {exc}", flush=True)
        _state["enabled"] = False
        return None


def _ticket_dict(row):
    row["created_at"] = row["created_at"].isoformat()
    row["reviewed_at"] = (
        row["reviewed_at"].isoformat() if row["reviewed_at"] else None
    )
    row["text"] = (row["text"] or "")[:200]
    return row


def recent(limit=20):
    """Return the most recent tickets for the demo / GET /tickets."""
    if not _state["enabled"]:
        return []
    try:
        with _LOCK, _state["conn"].cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                "SELECT id, created_at, text, queue, priority, confidence, review, "
                "final_queue, final_priority, reviewed_at "
                "FROM tickets ORDER BY id DESC LIMIT %s",
                (int(limit),),
            )
            rows = cur.fetchall()
        return [_ticket_dict(row) for row in rows]
    except Exception as exc:  # noqa: BLE001
        _state["error"] = str(exc)
        return []


def review_ticket(ticket_id, final_queue, final_priority):
    """Save both final labels together and return the updated ticket."""
    if not _state["enabled"]:
        raise StorageUnavailable("ticket storage is unavailable")
    try:
        with _LOCK, _state["conn"].cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                "UPDATE tickets SET final_queue = %s, final_priority = %s, "
                "reviewed_at = now() WHERE id = %s "
                "RETURNING id, created_at, text, queue, priority, confidence, "
                "review, final_queue, final_priority, reviewed_at",
                (final_queue, final_priority, ticket_id),
            )
            row = cur.fetchone()
        return _ticket_dict(row) if row else None
    except Exception as exc:  # noqa: BLE001 - surface storage outage to review API
        _state["error"] = str(exc)
        print(f"[db] review write failed, disabling storage: {exc}", flush=True)
        _state["enabled"] = False
        raise StorageUnavailable("ticket storage is unavailable") from exc


def count():
    if not _state["enabled"]:
        return 0
    try:
        with _LOCK, _state["conn"].cursor() as cur:
            cur.execute("SELECT count(*) FROM tickets")
            return int(cur.fetchone()[0])
    except Exception:  # noqa: BLE001
        return 0
