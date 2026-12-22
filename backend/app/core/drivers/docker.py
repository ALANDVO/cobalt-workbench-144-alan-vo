from typing import Dict, Any, Optional
import uuid
import sqlite3
import os
import json
from datetime import datetime, timezone

from .base import Sandbox, SandboxDriver


class DockerDriver(SandboxDriver):
    """Driver for Docker-based sandboxes with SQLite persistence."""

    # Use a default file-based DB path so :memory: doesn't lose data between connections
    DEFAULT_DB_PATH: str = "./data/sandboxes.db"

    def __init__(self, db_path: Optional[str] = None):
        self._db_path = db_path or self.DEFAULT_DB_PATH
        self._driver_name = "docker"
        self._init_db()

    def _init_db(self):
        db_dir = os.path.dirname(self._db_path) or "."
        os.makedirs(db_dir, exist_ok=True)
        conn = sqlite3.connect(self._db_path)
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS sandboxes (
                id TEXT PRIMARY KEY,
                name TEXT,
                driver TEXT DEFAULT 'docker',
                status TEXT DEFAULT 'created',
                config TEXT,
                created_at REAL
            )
        """
        )
        conn.commit()
        conn.close()

    def _get_conn(self):
        db_dir = os.path.dirname(self._db_path) or "."
        os.makedirs(db_dir, exist_ok=True)
        return sqlite3.connect(self._db_path)

    def _sandbox_from_row(self, row) -> Sandbox:
        config_val = row[4]
        config = None if config_val is None else (json.loads(config_val) if isinstance(config_val, str) else config_val)
        return Sandbox(
            id=row[0],
            name=row[1] if row[1] else None,
            driver=row[2] if row[2] else "",
            status=row[3] if row[3] else "pending",
            config=config,
            created_at=row[5] if row[5] else 0.0,
        )

    # Property to get current status from DB for a given sandbox
    def _get_status(self, sandbox_id: str) -> str:
        conn = self._get_conn()
        row = conn.execute("SELECT status FROM sandboxes WHERE id = ?", (sandbox_id,)).fetchone()
        conn.close()
        return row[0] if row else "pending"

    def create(self, name: Optional[str] = None, config: Optional[Dict[str, Any]] = None) -> Sandbox:
        now = datetime.now(timezone.utc).timestamp()
        sandbox_id = str(uuid.uuid4())
        conn = self._get_conn()
        conn.execute(
            "INSERT INTO sandboxes (id, name, driver, status, config, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (sandbox_id, name, self._driver_name, "created", json.dumps(config) if config is not None else None, now),
        )
        conn.commit()
        conn.close()
        return Sandbox(
            id=sandbox_id,
            name=name,
            driver=self._driver_name,
            status="created",
            config=config,
            created_at=now,
        )

    def start(self, sandbox_id: str) -> Sandbox:
        conn = self._get_conn()
        # Check if sandbox exists
        existing = conn.execute("SELECT * FROM sandboxes WHERE id = ?", (sandbox_id,)).fetchone()
        if not existing:
            conn.close()
            raise ValueError(f"Sandbox not found: {sandbox_id}")
        # Update status to running
        conn.execute("UPDATE sandboxes SET status = 'running' WHERE id = ?", (sandbox_id,))
        conn.commit()
        # Re-fetch to return updated state
        row = conn.execute("SELECT * FROM sandboxes WHERE id = ?", (sandbox_id,)).fetchone()
        conn.close()
        return self._sandbox_from_row(row)

    def stop(self, sandbox_id: str) -> Sandbox:
        conn = self._get_conn()
        # Check if sandbox exists
        existing = conn.execute("SELECT * FROM sandboxes WHERE id = ?", (sandbox_id,)).fetchone()
        if not existing:
            conn.close()
            raise ValueError(f"Sandbox not found: {sandbox_id}")
        # Update status to stopped
        conn.execute("UPDATE sandboxes SET status = 'stopped' WHERE id = ?", (sandbox_id,))
        conn.commit()
        # Re-fetch to return updated state
        row = conn.execute("SELECT * FROM sandboxes WHERE id = ?", (sandbox_id,)).fetchone()
        conn.close()
        return self._sandbox_from_row(row)

    def destroy(self, sandbox_id: str) -> bool:
        conn = self._get_conn()
        result = conn.execute("DELETE FROM sandboxes WHERE id = ?", (sandbox_id,)).rowcount
        conn.commit()
        conn.close()
        return result > 0

    def get(self, sandbox_id: str) -> Optional[Sandbox]:
        conn = self._get_conn()
        row = conn.execute("SELECT * FROM sandboxes WHERE id = ?", (sandbox_id,)).fetchone()
        conn.close()
        if not row:
            return None
        return self._sandbox_from_row(row)

    def list(self) -> list[Sandbox]:
        conn = self._get_conn()
        rows = conn.execute("SELECT * FROM sandboxes").fetchall()
        conn.close()
        return [self._sandbox_from_row(r) for r in rows]
