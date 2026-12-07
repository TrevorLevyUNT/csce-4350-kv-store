"""Append-only file storage (data.db) for persistence and startup replay."""

import json
import os
from typing import List


class AppendOnlyStorage:
    """Manages append-only writes and log replay for data.db."""

    def __init__(self, filepath: str = "data.db") -> None:
        self.filepath = filepath

    def append(self, tokens: List[str]) -> None:
        """Append a single command to the log and flush it to disk immediately."""
        with open(self.filepath, "a", encoding="utf-8") as db_file:
            db_file.write(json.dumps(tokens) + "\n")
            db_file.flush()
            os.fsync(db_file.fileno())

    def append_batch(self, commands: List[List[str]]) -> None:
        """Append multiple commands atomically (used for COMMIT) and fsync."""
        if not commands:
            return
        with open(self.filepath, "a", encoding="utf-8") as db_file:
            for tokens in commands:
                db_file.write(json.dumps(tokens) + "\n")
            db_file.flush()
            os.fsync(db_file.fileno())

    def load_commands(self) -> List[List[str]]:
        """Read all logged commands from disk for startup replay."""
        if not os.path.exists(self.filepath):
            return []

        commands: List[List[str]] = []
        with open(self.filepath, "r", encoding="utf-8") as db_file:
            for line in db_file:
                stripped = line.strip()
                if not stripped:
                    continue
                try:
                    parsed = json.loads(stripped)
                    if isinstance(parsed, list):
                        commands.append(parsed)
                except json.JSONDecodeError:
                    # Ignore any partial/corrupted trailing line from a crash
                    continue
        return commands