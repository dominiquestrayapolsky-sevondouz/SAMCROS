"""Shared SQLite task queue for the SAMCROS agent fleet.

The queue is the single source of truth for task state, leases, events and run
metadata. It is deliberately boring: one database, WAL mode, short transactions,
and idempotent claim/update statements. Workers are separate processes; the
supervisor reaps expired leases and restarts dead workers.
"""

from __future__ import annotations

import json
import os
import sqlite3
import time
from pathlib import Path
from typing import Any, Iterable, Sequence

from .config import DB_PATH, QUEUE_SCHEMA, SCHEMA

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS runs (
    run_id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    goal TEXT NOT NULL,
    base_commit TEXT NOT NULL,
    roles TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'queued',  -- queued/running/completed/failed/blocked/cancelled
    created_at REAL NOT NULL,
    finished_at REAL,
    fix_count INTEGER NOT NULL DEFAULT 0,
    max_fixes INTEGER NOT NULL DEFAULT 2,
    report_path TEXT,
    summary TEXT,
    error TEXT
);

CREATE TABLE IF NOT EXISTS tasks (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    role TEXT NOT NULL,
    goal TEXT NOT NULL,
    parent_id TEXT,
    depth INTEGER NOT NULL DEFAULT 0,
    priority INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'queued',  -- queued/running/succeeded/failed/blocked/cancelled
    attempts INTEGER NOT NULL DEFAULT 0,
    max_attempts INTEGER NOT NULL DEFAULT 3,
    lease_owner TEXT,
    lease_expires REAL,
    created_at REAL NOT NULL,
    started_at REAL,
    finished_at REAL,
    input TEXT NOT NULL,       -- JSON
    result TEXT,               -- JSON
    error TEXT,
    worktree TEXT,
    base_commit TEXT,
    patch_path TEXT,
    report_path TEXT,
    processed_at REAL
);

CREATE TABLE IF NOT EXISTS task_deps (
    task_id TEXT NOT NULL,
    dep_id TEXT NOT NULL,
    PRIMARY KEY (task_id, dep_id),
    FOREIGN KEY (task_id) REFERENCES tasks(id) ON DELETE CASCADE,
    FOREIGN KEY (dep_id) REFERENCES tasks(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_tasks_ready
    ON tasks(status, role, priority DESC, created_at ASC);
CREATE INDEX IF NOT EXISTS idx_tasks_run ON tasks(run_id, status);
CREATE INDEX IF NOT EXISTS idx_task_deps_dep ON task_deps(dep_id);

CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL NOT NULL,
    run_id TEXT,
    task_id TEXT,
    kind TEXT NOT NULL,
    message TEXT,
    data TEXT
);

CREATE INDEX IF NOT EXISTS idx_events_ts ON events(id ASC);

CREATE TABLE IF NOT EXISTS workers (
    name TEXT PRIMARY KEY,
    role TEXT NOT NULL,
    pid INTEGER,
    started_at REAL NOT NULL,
    last_heartbeat REAL NOT NULL,
    status TEXT NOT NULL DEFAULT 'alive'
);

CREATE TABLE IF NOT EXISTS bot_state (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at REAL NOT NULL
);
"""


def connect(db_path: str | Path | None = None, *, check_same_thread: bool = False) -> sqlite3.Connection:
    path = Path(db_path or DB_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(
        str(path),
        timeout=15.0,
        isolation_level=None,
        check_same_thread=check_same_thread,
    )
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA busy_timeout=15000")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db(db_path: str | Path | None = None) -> Path:
    path = Path(db_path or DB_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = connect(path)
    try:
        conn.executescript(SCHEMA_SQL)
        conn.execute(
            "INSERT OR IGNORE INTO meta(key, value) VALUES (?, ?)",
            ("schema", str(QUEUE_SCHEMA)),
        )
        conn.execute(
            "INSERT OR IGNORE INTO meta(key, value) VALUES (?, ?)",
            ("fleet_schema", SCHEMA),
        )
    finally:
        conn.close()
    return path


def _json(value: Any) -> str:
    return json.dumps(value, separators=(",", ":"), sort_keys=True)


def _loads(value: str | None, default: Any) -> Any:
    if value is None:
        return default
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return default


def _row_to_task(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if row is None:
        return None
    task = dict(row)
    task["input"] = _loads(task.get("input"), {})
    task["result"] = _loads(task.get("result"), None)
    return task


class Queue:
    """Thin, process-safe wrapper around the shared SQLite queue."""

    def __init__(self, db_path: str | Path | None = None, *, check_same_thread: bool = False) -> None:
        self.db_path = Path(db_path or DB_PATH)
        init_db(self.db_path)
        self.conn = connect(self.db_path, check_same_thread=check_same_thread)

    def close(self) -> None:
        try:
            self.conn.close()
        except Exception:  # noqa: BLE001
            pass

    # ------------------------------------------------------------ runs
    def create_run(
        self,
        run_id: str,
        kind: str,
        goal: str,
        base_commit: str,
        roles: Sequence[str],
        max_fixes: int = 2,
    ) -> dict[str, Any]:
        now = time.time()
        with self.conn:
            self.conn.execute(
                "INSERT INTO runs(run_id, kind, goal, base_commit, roles, status, created_at, max_fixes) "
                "VALUES (?, ?, ?, ?, ?, 'queued', ?, ?)",
                (run_id, kind, goal, base_commit, _json(list(roles)), now, max_fixes),
            )
        return self.get_run(run_id)

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        row = self.conn.execute("SELECT * FROM runs WHERE run_id=?", (run_id,)).fetchone()
        if row is None:
            return None
        run = dict(row)
        run["roles"] = _loads(run.get("roles"), [])
        return run

    def update_run(self, run_id: str, **values: Any) -> None:
        if not values:
            return
        allowed = {
            "status",
            "finished_at",
            "fix_count",
            "report_path",
            "summary",
            "error",
        }
        cols = [k for k in values if k in allowed]
        if not cols:
            return
        assignments = ", ".join(f"{k}=?" for k in cols)
        with self.conn:
            self.conn.execute(
                f"UPDATE runs SET {assignments} WHERE run_id=?",
                (*[values[k] for k in cols], run_id),
            )

    def add_fix(self, run_id: str) -> int:
        with self.conn:
            row = self.conn.execute("SELECT fix_count FROM runs WHERE run_id=?", (run_id,)).fetchone()
            count = int(row["fix_count"]) if row else 0
            self.conn.execute("UPDATE runs SET fix_count=fix_count+1 WHERE run_id=?", (run_id,))
        return count + 1

    def get_run_fix_count(self, run_id: str) -> int:
        row = self.conn.execute("SELECT fix_count FROM runs WHERE run_id=?", (run_id,)).fetchone()
        return int(row["fix_count"]) if row else 0

    # ------------------------------------------------------------ tasks
    def enqueue_task(
        self,
        *,
        run_id: str,
        role: str,
        goal: str,
        parent_id: str | None = None,
        depends_on: Iterable[str] = (),
        input: dict[str, Any] | None = None,
        priority: int = 0,
        depth: int = 0,
        max_attempts: int = 3,
        task_id: str | None = None,
    ) -> dict[str, Any]:
        from .util import new_task_id

        task_id = task_id or new_task_id(role)
        now = time.time()
        input_json = _json(input or {})
        with self.conn:
            self.conn.execute(
                "INSERT INTO tasks(id, run_id, role, goal, parent_id, depth, priority, status, "
                "attempts, max_attempts, created_at, input) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, 'queued', 0, ?, ?, ?)",
                (task_id, run_id, role, goal, parent_id, depth, priority, max_attempts, now, input_json),
            )
            for dep in depends_on:
                self.conn.execute("INSERT OR IGNORE INTO task_deps(task_id, dep_id) VALUES (?, ?)", (task_id, dep))
        return self.get_task(task_id)  # type: ignore[return-value]

    def get_task(self, task_id: str) -> dict[str, Any] | None:
        row = self.conn.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
        return _row_to_task(row)

    def tasks_for_run(self, run_id: str) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT * FROM tasks WHERE run_id=? ORDER BY created_at ASC, id ASC", (run_id,)
        ).fetchall()
        return [_row_to_task(r) for r in rows]  # type: ignore[misc]

    def tasks_for_role(self, role: str, run_id: str | None = None) -> list[dict[str, Any]]:
        if run_id:
            rows = self.conn.execute(
                "SELECT * FROM tasks WHERE run_id=? AND role=? ORDER BY created_at ASC", (run_id, role)
            ).fetchall()
        else:
            rows = self.conn.execute(
                "SELECT * FROM tasks WHERE role=? ORDER BY created_at ASC", (role,)
            ).fetchall()
        return [_row_to_task(r) for r in rows]  # type: ignore[misc]

    def block_blocked_tasks(self) -> int:
        """Mark queued tasks blocked when a dependency failed or was blocked."""

        rows = self.conn.execute(
            "SELECT t.id, t.status FROM tasks t WHERE t.status='queued'"
        ).fetchall()
        blocked = 0
        with self.conn:
            for row in rows:
                deps = self.conn.execute(
                    "SELECT d.dep_id, t.status FROM task_deps d JOIN tasks t ON t.id=d.dep_id WHERE d.task_id=?",
                    (row["id"],),
                ).fetchall()
                if any(d["status"] in ("failed", "blocked") for d in deps):
                    self.conn.execute(
                        "UPDATE tasks SET status='blocked', finished_at=?, error='dependency failed/blocked' WHERE id=?",
                        (time.time(), row["id"]),
                    )
                    blocked += 1
        return blocked

    def claim(self, role: str, worker: str, lease_ttl: float) -> dict[str, Any] | None:
        """Atomically claim one ready queued task for a role.

        A task is ready when all dependencies are succeeded or cancelled and the
        task itself is queued. The update is conditional so two workers cannot
        claim the same row.
        """

        now = time.time()
        candidates = self.conn.execute(
            "SELECT id FROM tasks "
            "WHERE status='queued' AND role=? "
            "ORDER BY priority DESC, created_at ASC, id ASC",
            (role,),
        ).fetchall()
        for row in candidates:
            task_id = row["id"]
            deps = self.conn.execute(
                "SELECT d.dep_id, t.status FROM task_deps d JOIN tasks t ON t.id=d.dep_id WHERE d.task_id=?",
                (task_id,),
            ).fetchall()
            if any(d["status"] not in ("succeeded", "cancelled") for d in deps):
                continue
            cur = self.conn.execute(
                "UPDATE tasks SET status='running', lease_owner=?, lease_expires=?, started_at=?, "
                "attempts=attempts+1 WHERE id=? AND status='queued'",
                (worker, now + lease_ttl, now, task_id),
            )
            if cur.rowcount == 1:
                self.conn.execute(
                    "INSERT INTO workers(name, role, pid, started_at, last_heartbeat, status) "
                    "VALUES (?, ?, NULL, ?, ?, 'alive') "
                    "ON CONFLICT(name) DO UPDATE SET role=excluded.role, last_heartbeat=excluded.last_heartbeat, status='alive'",
                    (worker, role, now, now),
                )
                task = self.get_task(task_id)
                if task is not None:
                    self.add_event(
                        run_id=task["run_id"],
                        task_id=task_id,
                        kind="task_started",
                        message=f"{role} claimed task",
                        data={"worker": worker, "attempt": task["attempts"]},
                    )
                return task
        return None

    def heartbeat(self, task_id: str, worker: str, lease_ttl: float) -> bool:
        now = time.time()
        cur = self.conn.execute(
            "UPDATE tasks SET lease_expires=? WHERE id=? AND status='running' AND lease_owner=?",
            (now + lease_ttl, task_id, worker),
        )
        if cur.rowcount == 1:
            self.conn.execute(
                "UPDATE workers SET last_heartbeat=? WHERE name=?", (now, worker)
            )
        return cur.rowcount == 1

    def finish_task(
        self,
        task_id: str,
        worker: str,
        *,
        status: str,
        result: dict[str, Any] | None = None,
        error: str | None = None,
        patch_path: str | None = None,
        report_path: str | None = None,
        worktree: str | None = None,
    ) -> bool:
        now = time.time()
        with self.conn:
            cur = self.conn.execute(
                "UPDATE tasks SET status=?, result=?, error=?, patch_path=?, report_path=?, "
                "worktree=COALESCE(?, worktree), finished_at=?, lease_owner=NULL, lease_expires=NULL "
                "WHERE id=? AND status='running' AND lease_owner=?",
                (
                    status,
                    _json(result) if result is not None else None,
                    error,
                    patch_path,
                    report_path,
                    worktree,
                    now,
                    task_id,
                    worker,
                ),
            )
            if cur.rowcount == 1:
                self.add_event(
                    run_id=self.get_task(task_id)["run_id"] if self.get_task(task_id) else None,
                    task_id=task_id,
                    kind="task_finished",
                    message=f"{status}: {task_id}",
                    data={"result": result or {}},
                )
                return True
        return False

    def requeue_expired(self, lease_ttl: float) -> list[dict[str, Any]]:
        """Return expired leases to the queue, or fail them at max attempts."""

        now = time.time()
        rows = self.conn.execute(
            "SELECT id, run_id, role, attempts, max_attempts FROM tasks "
            "WHERE status='running' AND lease_expires < ?",
            (now,),
        ).fetchall()
        requeued: list[dict[str, Any]] = []
        with self.conn:
            for row in rows:
                if int(row["attempts"]) >= int(row["max_attempts"]):
                    self.conn.execute(
                        "UPDATE tasks SET status='failed', error='lease expired and max attempts reached', "
                        "finished_at=?, lease_owner=NULL, lease_expires=NULL WHERE id=?",
                        (now, row["id"]),
                    )
                    self.add_event(
                        run_id=row["run_id"],
                        task_id=row["id"],
                        kind="task_failed",
                        message="lease expired at max attempts",
                        data={"reason": "lease_expired"},
                    )
                else:
                    self.conn.execute(
                        "UPDATE tasks SET status='queued', lease_owner=NULL, lease_expires=NULL, "
                        "error='lease expired; requeued' WHERE id=?",
                        (row["id"],),
                    )
                    self.add_event(
                        run_id=row["run_id"],
                        task_id=row["id"],
                        kind="lease_recovered",
                        message="expired lease requeued",
                        data={"attempts": int(row["attempts"])},
                    )
                    requeued.append(row["id"])
        return requeued

    def recover_stale_workers(self) -> int:
        """Mark workers whose PID is gone as dead; the supervisor restarts them."""

        import os

        now = time.time()
        dead = 0
        for row in self.conn.execute("SELECT name, pid FROM workers").fetchall():
            pid = row["pid"]
            if pid is None:
                continue
            try:
                os.kill(int(pid), 0)
            except OSError:
                self.conn.execute(
                    "UPDATE workers SET status='dead', last_heartbeat=? WHERE name=?",
                    (now, row["name"]),
                )
                dead += 1
        return dead

    def heartbeat_worker(self, name: str, role: str, pid: int) -> None:
        now = time.time()
        with self.conn:
            self.conn.execute(
                "INSERT INTO workers(name, role, pid, started_at, last_heartbeat, status) "
                "VALUES (?, ?, ?, ?, ?, 'alive') "
                "ON CONFLICT(name) DO UPDATE SET role=excluded.role, pid=excluded.pid, "
                "last_heartbeat=excluded.last_heartbeat, status='alive'",
                (name, role, pid, now, now),
            )

    def set_worker_status(self, name: str, status: str) -> None:
        with self.conn:
            self.conn.execute("UPDATE workers SET status=? WHERE name=?", (status, name))

    def workers(self) -> list[dict[str, Any]]:
        rows = self.conn.execute("SELECT * FROM workers ORDER BY role, name").fetchall()
        return [dict(r) for r in rows]

    # ------------------------------------------------------------ events
    def add_event(
        self,
        *,
        run_id: str | None,
        task_id: str | None,
        kind: str,
        message: str,
        data: dict[str, Any] | None = None,
    ) -> int:
        cur = self.conn.execute(
            "INSERT INTO events(ts, run_id, task_id, kind, message, data) VALUES (?, ?, ?, ?, ?, ?)",
            (time.time(), run_id, task_id, kind, message, _json(data or {})),
        )
        return int(cur.lastrowid or 0)

    def events_since(self, last_id: int = 0, limit: int = 200) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT * FROM events WHERE id > ? ORDER BY id ASC LIMIT ?",
            (last_id, limit),
        ).fetchall()
        out = []
        for row in rows:
            item = dict(row)
            item["data"] = _loads(item.get("data"), {})
            out.append(item)
        return out

    def last_event_id(self) -> int:
        row = self.conn.execute("SELECT MAX(id) AS id FROM events").fetchone()
        return int(row["id"] or 0)

    # ------------------------------------------------------------ bot state
    def get_bot_state(self, key: str, default: str | None = None) -> str | None:
        row = self.conn.execute("SELECT value FROM bot_state WHERE key=?", (key,)).fetchone()
        return row["value"] if row else default

    def set_bot_state(self, key: str, value: str) -> None:
        with self.conn:
            self.conn.execute(
                "INSERT INTO bot_state(key, value, updated_at) VALUES (?, ?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
                (key, value, time.time()),
            )

    # ------------------------------------------------------------ stats
    def unprocessed_terminal_tasks(self) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT * FROM tasks WHERE status IN ('succeeded','failed') AND processed_at IS NULL "
            "ORDER BY created_at ASC"
        ).fetchall()
        return [_row_to_task(r) for r in rows]  # type: ignore[misc]

    def mark_processed(self, task_id: str) -> None:
        with self.conn:
            self.conn.execute("UPDATE tasks SET processed_at=? WHERE id=?", (time.time(), task_id))

    def active_run_ids(self) -> list[str]:
        rows = self.conn.execute(
            "SELECT run_id FROM runs WHERE status NOT IN ('completed','failed','blocked','cancelled') "
            "ORDER BY created_at ASC"
        ).fetchall()
        return [row["run_id"] for row in rows]

    def stats(self) -> dict[str, Any]:
        rows = self.conn.execute("SELECT status, COUNT(*) AS n FROM tasks GROUP BY status").fetchall()
        by_status = {r["status"]: int(r["n"]) for r in rows}
        runs = self.conn.execute(
            "SELECT run_id, kind, status, created_at, finished_at, fix_count FROM runs ORDER BY created_at DESC LIMIT 20"
        ).fetchall()
        return {
            "tasks": by_status,
            "total_tasks": sum(by_status.values()),
            "runs": [dict(r) for r in runs],
            "workers": self.workers(),
        }


def task_id_for(run_id: str, role: str, seq: int) -> str:
    return f"{run_id}-{role}-{seq:03d}"


def iter_run_tasks(run_id: str) -> Iterable[dict[str, Any]]:
    conn = connect()
    try:
        rows = conn.execute(
            "SELECT * FROM tasks WHERE run_id=? ORDER BY created_at ASC, id ASC", (run_id,)
        ).fetchall()
        for row in rows:
            yield _row_to_task(row)  # type: ignore[misc]
    finally:
        conn.close()