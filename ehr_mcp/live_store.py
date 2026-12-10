"""Process-safe local event journal for one live MCP connection per run."""

import json
import fcntl
import os
import sqlite3
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from .history_sources import TIME_POLICIES


DEFAULT_DB = Path(__file__).resolve().parents[1] / "local_work" / "live" / "runs.sqlite3"
# Hold the advisory lock for the lifetime of the MCP process even if it creates
# another Store object. A forked child must not keep the parent's lock alive.
_owners = {}


def _drop_inherited():
    for descriptor in _owners.values():
        os.close(descriptor)
    _owners.clear()


os.register_at_fork(after_in_child=_drop_inherited)


def timestamp():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


class Store:
    def __init__(self, db_path=None):
        self.db_path = Path(db_path or DEFAULT_DB).resolve()
        self.db_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        # The journal contains arguments and returned EHR material. Set the mode
        # before SQLite initializes the DB or creates its companion journal.
        fd = os.open(self.db_path, os.O_CREAT | os.O_RDWR, 0o600)
        os.close(fd)
        with closing(self._open()) as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS runs (
                    id TEXT PRIMARY KEY, case_id TEXT NOT NULL, condition TEXT NOT NULL,
                    status TEXT NOT NULL, client_name TEXT, created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS run_policies (
                    run_id TEXT PRIMARY KEY REFERENCES runs(id), time_policy TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS events (
                    run_id TEXT NOT NULL REFERENCES runs(id), seq INTEGER NOT NULL,
                    type TEXT NOT NULL, call_id TEXT, tool TEXT, data TEXT NOT NULL, at TEXT NOT NULL,
                    PRIMARY KEY (run_id, seq)
                );
                CREATE TABLE IF NOT EXISTS open_calls (
                    run_id TEXT NOT NULL REFERENCES runs(id), call_id TEXT NOT NULL,
                    tool TEXT NOT NULL, sim_time TEXT, PRIMARY KEY (run_id, call_id)
                );
            """)

    def _open(self):
        db = sqlite3.connect(self.db_path, timeout=15, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        return db

    @contextmanager
    def _write(self):
        with closing(self._open()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            yield db

    @staticmethod
    def _run(db, run_id):
        row = db.execute("SELECT runs.*, COALESCE(p.time_policy, 'legacy_proxy') AS time_policy FROM runs LEFT JOIN run_policies p ON runs.id=p.run_id WHERE runs.id=?", (run_id,)).fetchone()
        if row is None:
            raise KeyError("unknown run")
        return dict(row, run_id=row["id"])

    @staticmethod
    def _append(db, run_id, kind, *, call_id=None, tool=None, **fields):
        at = timestamp()
        db.execute("""
            INSERT INTO events (run_id, seq, type, call_id, tool, data, at)
            SELECT ?, COALESCE(MAX(seq), 0) + 1, ?, ?, ?, ?, ? FROM events WHERE run_id=?
        """, (run_id, kind, call_id, tool, json.dumps(fields, ensure_ascii=False, allow_nan=False), at, run_id))
        db.execute("UPDATE runs SET updated_at=? WHERE id=?", (at, run_id))

    def create_run(self, case_id, condition, time_policy="strict"):
        if time_policy not in TIME_POLICIES:
            raise ValueError("invalid_time_policy")
        run_id = uuid4().hex
        with self._write() as db:
            at = timestamp()
            db.execute("INSERT INTO runs VALUES (?, ?, ?, 'waiting', NULL, ?, ?)",
                       (run_id, case_id, condition, at, at))
            db.execute("INSERT INTO run_policies VALUES (?, ?)", (run_id, time_policy))
            return self._run(db, run_id)

    def _lock_path(self, run_id):
        return self.db_path.with_name("." + self.db_path.name + "." + run_id + ".lock")

    def _recover_if_abandoned(self, row):
        if row["status"] != "connected":
            return row
        lock = self._lock_path(row["id"])
        try:
            # An independent open file description conflicts even in the same
            # process. The kernel releases the owner's lock on process death.
            with lock.open("rb") as probe:
                try:
                    fcntl.flock(probe, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    return row
        except FileNotFoundError:
            pass  # A concurrent terminal transaction may have just removed it.
        self.interrupt(row["id"], "adapter_disconnected")
        with closing(self._open()) as db:
            return self._run(db, row["id"])

    def _release(self, run_id):
        path = self._lock_path(run_id)
        descriptor = _owners.pop(path, None)
        if descriptor is not None:
            os.close(descriptor)
        path.unlink(missing_ok=True)

    def get_run(self, run_id):
        with closing(self._open()) as db:
            row = self._run(db, run_id)
        return self._recover_if_abandoned(row)

    def list_runs(self):
        with closing(self._open()) as db:
            rows = [dict(row, run_id=row["id"]) for row in db.execute("SELECT runs.*, COALESCE(p.time_policy, 'legacy_proxy') AS time_policy FROM runs LEFT JOIN run_policies p ON runs.id=p.run_id ORDER BY runs.rowid DESC")]
        return [self._recover_if_abandoned(row) for row in rows]

    def _delete_run(self, db, run_id):
        db.execute("DELETE FROM open_calls WHERE run_id=?", (run_id,))
        db.execute("DELETE FROM events WHERE run_id=?", (run_id,))
        db.execute("DELETE FROM run_policies WHERE run_id=?", (run_id,))
        db.execute("DELETE FROM runs WHERE id=?", (run_id,))

    def archive_completed(self, run_id, destination):
        with self._write() as draft:
            with destination._write() as archive:
                already_saved = archive.execute("SELECT 1 FROM runs WHERE id=?", (run_id,)).fetchone()
                if already_saved:
                    return self._run(archive, run_id)
                run = self._run(draft, run_id)
                if run["status"] != "completed":
                    raise ValueError("run_not_completed")
                archive.execute(
                    """INSERT INTO runs(id, case_id, condition, status, client_name, created_at, updated_at)
                       VALUES (:id, :case_id, :condition, :status, :client_name, :created_at, :updated_at)""", run
                )
                archive.execute("INSERT INTO run_policies VALUES (?, ?)", (run_id, run["time_policy"]))
                archive.executemany(
                    "INSERT INTO events(run_id, seq, type, call_id, tool, data, at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    draft.execute("SELECT run_id, seq, type, call_id, tool, data, at FROM events WHERE run_id=?",
                                  (run_id,)),
                )
            # The replay is durable before the temporary session is removed.
            self._delete_run(draft, run_id)
            return run

    def discard_finished(self, run_id):
        with self._write() as draft:
            if self._run(draft, run_id)["status"] not in {"completed", "interrupted"}:
                raise ValueError("run_not_finished")
            self._delete_run(draft, run_id)

    def events(self, run_id, after=0):
        if not isinstance(after, int) or after < 0:
            raise ValueError("invalid event cursor")
        self.get_run(run_id)
        with closing(self._open()) as db:
            rows = db.execute("""
                SELECT seq, type, call_id, tool, data, at FROM events
                WHERE run_id=? AND seq>? ORDER BY seq
            """, (run_id, after))
            return [dict(seq=row["seq"], type=row["type"], call_id=row["call_id"], tool=row["tool"],
                         at=row["at"], **json.loads(row["data"])) for row in rows]

    def connect(self, run_id, client_name):
        acquired = False
        try:
            with self._write() as db:
                if self._run(db, run_id)["status"] != "waiting":
                    raise ValueError("run is not waiting")
                path = self._lock_path(run_id)
                descriptor = os.open(path, os.O_CREAT | os.O_RDWR, 0o600)
                try:
                    fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BaseException:
                    os.close(descriptor)
                    raise
                _owners[path] = descriptor
                acquired = True
                db.execute("UPDATE runs SET status='connected', client_name=? WHERE id=?", (client_name, run_id))
                self._append(db, run_id, "connected", client_name=client_name)
        except BaseException:
            if acquired:
                self._release(run_id)
            raise

    def start_call(self, run_id, tool, arguments, sim_time=None):
        with self._write() as db:
            if self._run(db, run_id)["status"] != "connected":
                raise ValueError("run is not connected")
            call_id = uuid4().hex
            db.execute("INSERT INTO open_calls VALUES (?, ?, ?, ?)", (run_id, call_id, tool, sim_time))
            self._append(db, run_id, "call_started", call_id=call_id, tool=tool,
                         arguments=arguments, sim_time=sim_time)
            return call_id

    def _close_pending(self, db, run_id, reason):
        for call in db.execute("SELECT * FROM open_calls WHERE run_id=? ORDER BY rowid", (run_id,)).fetchall():
            self._append(db, run_id, "call_failed", call_id=call["call_id"], tool=call["tool"],
                         result={"error": reason}, sim_time=call["sim_time"])
        db.execute("DELETE FROM open_calls WHERE run_id=?", (run_id,))

    def finish_call(self, run_id, call_id, result, failed=False, sim_time=None, submitted=False):
        with self._write() as db:
            if self._run(db, run_id)["status"] != "connected":
                raise ValueError("run is not connected")
            call = db.execute("SELECT tool FROM open_calls WHERE run_id=? AND call_id=?",
                              (run_id, call_id)).fetchone()
            if call is None:
                raise ValueError("call is not open in this run")
            db.execute("DELETE FROM open_calls WHERE run_id=? AND call_id=?", (run_id, call_id))
            terminal = submitted and not failed
            if terminal:
                self._close_pending(db, run_id, "run_completed")
            self._append(db, run_id, "call_failed" if failed else "call_returned",
                         call_id=call_id, tool=call["tool"], result=result, sim_time=sim_time)
            if terminal:
                self._append(db, run_id, "ended", call_id=call_id, tool=call["tool"], sim_time=sim_time)
                db.execute("UPDATE runs SET status='completed' WHERE id=?", (run_id,))
        if terminal:
            self._release(run_id)

    def interrupt(self, run_id, reason="client_disconnected"):
        with self._write() as db:
            if self._run(db, run_id)["status"] not in {"completed", "interrupted"}:
                self._close_pending(db, run_id, reason)
                self._append(db, run_id, "interrupted", reason=reason)
                db.execute("UPDATE runs SET status='interrupted' WHERE id=?", (run_id,))
        self._release(run_id)
