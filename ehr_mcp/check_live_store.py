"""Exercise SQLite journaling, concurrent writers and loss of the MCP process."""

from concurrent.futures import ProcessPoolExecutor
from contextlib import contextmanager
from multiprocessing import get_context
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from .live_store import Store


def send_calls(db, run_id, tag):
    store = Store(db)
    for n in range(4):
        ident = store.start_call(run_id, "inspect", {"tag": tag, "n": n}, "start")
        store.finish_call(run_id, ident, {"ack": True}, sim_time="end")


def own_connection(db, run_id, ready):
    store = Store(db)
    store.connect(run_id, "adapter")
    store.start_call(run_id, "inspect", {})
    ready.send(True)
    ready.recv()


@contextmanager
def owner(db, run_id):
    spawn = get_context("spawn")
    parent, child = spawn.Pipe()
    worker = spawn.Process(target=own_connection, args=(db, run_id, child))
    worker.start()
    child.close()
    try:
        if not parent.poll(15) or not parent.recv():
            raise TimeoutError("adapter failed to connect")
        yield worker
    finally:
        if worker.is_alive():
            worker.kill()
        worker.join(10)
        worker.close()
        parent.close()


class JournalTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db = Path(folder.name) / "journal.sqlite3"
        self.store = Store(self.db)
        self.run = self.store.create_run("test", "test")["run_id"]

    def test_concurrent_calls_and_cursor(self):
        another = self.store.create_run("other", "other")["run_id"]
        self.store.connect(self.run, "local adapter")
        with ProcessPoolExecutor(max_workers=3, mp_context=get_context("spawn")) as pool:
            tasks = [pool.submit(send_calls, self.db, self.run, n) for n in range(3)]
            for task in tasks:
                task.result(timeout=30)
        self.assertEqual(self.store.get_run(self.run)["status"], "connected")
        events = self.store.events(self.run)
        self.assertEqual([e["seq"] for e in events], list(range(1, 26)))
        self.assertEqual(self.store.events(self.run, after=13), events[13:])
        self.assertEqual(self.store.events(another), [])
        for e in events:
            if e["type"] == "call_started":
                returned, = [r for r in events if r["call_id"] == e["call_id"] and r["type"] == "call_returned"]
                self.assertGreater(returned["seq"], e["seq"])
                self.assertEqual(returned["result"], {"ack": True})
        self.store.interrupt(self.run)

    def test_one_receipt_and_invalid_transitions(self):
        with self.assertRaises(KeyError):
            self.store.events("absent")
        with self.assertRaises(ValueError):
            self.store.start_call(self.run, "inspect", {})
        self.store.connect(self.run, "client")
        with self.assertRaises(ValueError):
            self.store.connect(self.run, "second")
        pending = self.store.start_call(self.run, "inspect", {})
        declined = self.store.start_call(self.run, "submit_answer", {})
        self.store.finish_call(self.run, declined, {"error": "invalid"}, failed=True, submitted=True)
        self.assertEqual(self.store.get_run(self.run)["status"], "connected")
        submission = self.store.start_call(self.run, "submit_answer", {})
        self.store.finish_call(self.run, submission, {"received": True}, submitted=True)
        with self.assertRaises(ValueError):
            self.store.finish_call(self.run, submission, {}, submitted=True)
        with self.assertRaises(ValueError):
            self.store.finish_call(self.run, pending, {})
        self.store.interrupt(self.run)
        replay = Store(self.db)
        self.assertEqual(replay.get_run(self.run)["status"], "completed")
        tail = replay.events(self.run)[-3:]
        self.assertEqual([(e["type"], e["call_id"]) for e in tail],
                         [("call_failed", pending), ("call_returned", submission), ("ended", submission)])
        self.assertEqual(tail[1]["result"], {"received": True})

    def test_killed_owner_recovers_once_in_all_read_paths(self):
        for read in ["get_run", "list_runs", "events"]:
            with self.subTest(read=read):
                run = self.store.create_run("test", "test")["run_id"]
                with owner(self.db, run) as worker:
                    self.assertEqual(self.store.get_run(run)["status"], "connected")
                    self.assertEqual([e["type"] for e in self.store.events(run)], ["connected", "call_started"])
                    worker.kill()
                    worker.join(10)
                    self.assertFalse(worker.is_alive())
                    method = getattr(self.store, read)
                    method() if read == "list_runs" else method(run)
                    # A new Store emulates a separate observer or later replay.
                    observer = Store(self.db)
                    self.assertEqual(observer.get_run(run)["status"], "interrupted")
                    self.assertEqual([e["type"] for e in observer.events(run)],
                                     ["connected", "call_started", "call_failed", "interrupted"])
                    observer.interrupt(run)
                    self.assertEqual(len(observer.events(run)), 4)


if __name__ == "__main__":
    unittest.main()
