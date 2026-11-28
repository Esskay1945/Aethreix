"""Persistent mission snapshots and replayable progress events for a single API process."""
import json
import sqlite3
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing


class MissionStore:
    def __init__(self, path):
        self.path = path
        self.pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="mission")
        self.slots = threading.BoundedSemaphore(12)
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("CREATE TABLE IF NOT EXISTS missions (id TEXT PRIMARY KEY, created REAL, snapshot TEXT)")
            db.execute("CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY, mission TEXT, kind TEXT, data TEXT)")
            db.execute("CREATE INDEX IF NOT EXISTS mission_events ON events(mission, id)")
            for (row,) in db.execute("SELECT snapshot FROM missions WHERE json_extract(snapshot,'$.status') IN ('created','running')").fetchall():
                mission = json.loads(row)
                mission["status"] = "failed"
                self._write(db, mission, "mission_error", {"message": "Server restarted before completion."})

    def _write(self, db, mission, kind, data):
        db.execute("INSERT OR REPLACE INTO missions VALUES (?,?,?)", (mission["id"], mission["created_at"], json.dumps(mission)))
        db.execute("INSERT INTO events(mission,kind,data) VALUES (?,?,?)", (mission["id"], kind, json.dumps(data)))

    def save(self, mission, kind, data):
        with closing(sqlite3.connect(self.path)) as db, db:
            self._write(db, mission, kind, data)

    def create(self, request, agent):
        if not self.slots.acquire(blocking=False):
            raise RuntimeError("Mission queue is full.")
        m = {**request, "id": uuid.uuid4().hex, "created_at": time.time(), "status": "created",
             "steps": [], "progress": 0, "results": None}
        try:
            self.save(m, "mission_start", {"mission_id": m["id"], "query": m["query"]})
            self.pool.submit(self._run, dict(m), agent)
        except Exception:
            self.slots.release()
            raise
        return m

    def _run(self, m, agent):
        def on_step(kind, step, progress):
            m.update(status="running", progress=progress)
            event = {"step": step, "name": step.replace("_", " ").title(), "progress": progress}
            if kind == "step_done":
                m["steps"].append({**event, "status": "done"})
            self.save(m, kind, event)
        try:
            ctx = {**m["location"], "selectedYear": m["selectedYear"], "aoi": m["aoi"]}
            result = agent.execute_pipeline(m["query"], ctx, on_step=on_step)
            m.update(status="complete", progress=100, results=result)
            self.save(m, "mission_complete", {"mission_id": m["id"], "result": result})
        except Exception:
            m.update(status="failed")
            self.save(m, "mission_error", {"message": "Mission could not finish. Check the requested dates and provider status."})
        finally:
            self.slots.release()

    def get(self, mission_id):
        with closing(sqlite3.connect(self.path)) as db:
            row = db.execute("SELECT snapshot FROM missions WHERE id=?", (mission_id,)).fetchone()
        return json.loads(row[0]) if row else None

    def events(self, mission_id, cursor):
        with closing(sqlite3.connect(self.path)) as db:
            return db.execute("SELECT id,kind,data FROM events WHERE mission=? AND id>? ORDER BY id",
                              (mission_id, cursor)).fetchall()
