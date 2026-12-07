"""Command execution engine, transaction handling, and log replay."""

import copy
import shlex
import time

from index import CustomHash, CustomIndex
from storage import AppendOnlyStorage


class KVEngine:
    """Executes key-value commands against CustomIndex with AppendOnlyStorage."""

    def __init__(self, db_path: str = "data.db") -> None:
        self.index = CustomIndex()
        self.storage = AppendOnlyStorage(db_path)
        self._in_transaction = False
        self._tx_snapshot: CustomIndex | None = None
        self._tx_log: list[list[str]] = []
        self._replay_log()

    def _replay_log(self) -> None:
        """Rebuild the in-memory index from data.db on startup."""
        for tokens in self.storage.load_commands():
            self._execute_tokens(tokens, persist=False)

    def _record_write(self, tokens: list[str], persist: bool) -> None:
        """Persist a write immediately, or buffer it if inside a transaction."""
        if not persist:
            return
        # Buffer writes in memory during a transaction; flush only on COMMIT
        if self._in_transaction:
            self._tx_log.append(tokens)
        else:
            self.storage.append(tokens)

    def execute_line(self, line: str) -> str | None:
        """Parse a raw CLI line and return the output string (or None on EXIT)."""
        stripped = line.strip()
        if not stripped:
            return ""
        try:
            tokens = shlex.split(stripped)
        except ValueError:
            tokens = stripped.split()
        if not tokens:
            return ""
        return self._execute_tokens(tokens, persist=True)

    def _execute_tokens(self, tokens: list[str], persist: bool) -> str | None:
        cmd = tokens[0].upper()
        args = tokens[1:]

        if cmd == "EXIT":
            return None

        # --- Transactions ---
        if cmd == "BEGIN":
            if self._in_transaction:
                return "ERR transaction already in progress"
            # Snapshot the current index so ABORT can restore pre-transaction state
            self._in_transaction = True
            self._tx_snapshot = copy.deepcopy(self.index)
            self._tx_log = []
            return "OK"

        if cmd == "COMMIT":
            if not self._in_transaction:
                return "ERR no transaction in progress"
            # Persist all buffered transaction writes atomically to data.db
            self.storage.append_batch(self._tx_log)
            self._in_transaction = False
            self._tx_snapshot = None
            self._tx_log = []
            return "OK"

        if cmd == "ABORT":
            if not self._in_transaction:
                return "ERR no transaction in progress"
            # Roll back in-memory state to the snapshot taken at BEGIN
            if self._tx_snapshot is not None:
                self.index = self._tx_snapshot
            self._in_transaction = False
            self._tx_snapshot = None
            self._tx_log = []
            return "OK"

        # --- Basic ---
        if cmd == "SET":
            if len(args) < 2:
                return "ERR usage: SET <key> <value>"
            key, value = args[0], " ".join(args[1:])
            self.index.set_entry(key, value, entry_type="string")
            self._record_write(["SET", key, value], persist)
            return "OK"

        if cmd == "GET":
            if len(args) != 1:
                return "ERR usage: GET <key>"
            entry = self.index.get_entry(args[0])
            if entry is None:
                return "ERR key not found"
            if entry.entry_type != "string":
                return "ERR wrong type"
            return str(entry.value)

        # --- Deletion & Existence ---
        if cmd == "DEL":
            if len(args) != 1:
                return "ERR usage: DEL <key>"
            deleted = self.index.delete(args[0])
            if deleted:
                self._record_write(["DEL", args[0]], persist)
                return "1"
            return "0"

        if cmd == "EXISTS":
            if len(args) != 1:
                return "ERR usage: EXISTS <key>"
            return "1" if self.index.exists(args[0]) else "0"

        # --- Multi-ops ---
        if cmd == "MSET":
            if len(args) < 2 or len(args) % 2 != 0:
                return "ERR usage: MSET <k1> <v1> ..."
            for i in range(0, len(args), 2):
                self.index.set_entry(args[i], args[i + 1], entry_type="string")
            self._record_write(["MSET"] + args, persist)
            return "OK"

        if cmd == "MGET":
            if len(args) < 1:
                return "ERR usage: MGET <k1> <k2> ..."
            results: list[str] = []
            for key in args:
                entry = self.index.get_entry(key)
                if entry is None or entry.entry_type != "string":
                    results.append("nil")
                else:
                    results.append(str(entry.value))
            return "\n".join(results)

        # --- Expiration ---
        if cmd == "EXPIRE":
            if len(args) != 2:
                return "ERR usage: EXPIRE <key> <seconds>"
            try:
                seconds = float(args[1])
            except ValueError:
                return "ERR invalid timeout"
            # Store absolute Unix timestamp so TTL survives restarts
            expires_at = time.time() + seconds
            if self.index.set_expiration(args[0], expires_at):
                self._record_write(["EXPIREAT", args[0], str(expires_at)], persist)
                return "1"
            return "0"

        if cmd == "EXPIREAT":
            # Internal command used during log replay for absolute timestamps
            if len(args) == 2:
                self.index.set_expiration(args[0], float(args[1]))
            return "1"

        if cmd == "TTL":
            if len(args) != 1:
                return "ERR usage: TTL <key>"
            return str(self.index.get_ttl(args[0]))

        # --- Range Queries ---
        if cmd == "RANGE":
            if len(args) != 2:
                return "ERR usage: RANGE <start> <end>"
            keys = self.index.range_keys(args[0], args[1])
            keys.append("END")
            return "\n".join(keys)

        # --- Hashes ---
        if cmd == "HSET":
            if len(args) < 3:
                return "ERR usage: HSET <hash> <key> <value>"
            hkey, field, value = args[0], args[1], " ".join(args[2:])
            entry = self.index.get_entry(hkey)
            if entry is None:
                hmap = CustomHash()
                added = hmap.set_field(field, value)
                self.index.set_entry(hkey, hmap, entry_type="hash")
            elif entry.entry_type == "hash":
                added = entry.value.set_field(field, value)
            else:
                return "ERR wrong type"
            self._record_write(["HSET", hkey, field, value], persist)
            return str(added)

        if cmd == "HGET":
            if len(args) != 2:
                return "ERR usage: HGET <hash> <key>"
            entry = self.index.get_entry(args[0])
            if entry is None:
                return "nil"
            if entry.entry_type != "hash":
                return "ERR wrong type"
            val = entry.value.get_field(args[1])
            return val if val is not None else "nil"

        if cmd == "HGETALL":
            if len(args) != 1:
                return "ERR usage: HGETALL <hash>"
            entry = self.index.get_entry(args[0])
            if entry is None:
                return ""
            if entry.entry_type != "hash":
                return "ERR wrong type"
            lines: list[str] = []
            for item in entry.value.get_all():
                lines.append(f"{item.field} {item.value}")
            return "\n".join(lines)

        # --- Lists ---
        if cmd in ("LPUSH", "RPUSH"):
            if len(args) < 2:
                return f"ERR usage: {cmd} <key> <value>"
            key, value = args[0], " ".join(args[1:])
            entry = self.index.get_entry(key)
            if entry is None:
                lst: list[str] = [value]
                self.index.set_entry(key, lst, entry_type="list")
                new_len = 1
            elif entry.entry_type == "list":
                if cmd == "LPUSH":
                    entry.value.insert(0, value)
                else:
                    entry.value.append(value)
                new_len = len(entry.value)
            else:
                return "ERR wrong type"
            self._record_write([cmd, key, value], persist)
            return str(new_len)

        if cmd in ("LPOP", "RPOP"):
            if len(args) != 1:
                return f"ERR usage: {cmd} <key>"
            key = args[0]
            entry = self.index.get_entry(key)
            if entry is None:
                return "nil"
            if entry.entry_type != "list":
                return "ERR wrong type"
            if not entry.value:
                return "nil"
            popped = entry.value.pop(0) if cmd == "LPOP" else entry.value.pop()
            self._record_write([cmd, key], persist)
            return str(popped)

        if cmd == "LRANGE":
            if len(args) != 3:
                return "ERR usage: LRANGE <key> <start> <stop>"
            entry = self.index.get_entry(args[0])
            if entry is None:
                return ""
            if entry.entry_type != "list":
                return "ERR wrong type"
            try:
                start, stop = int(args[1]), int(args[2])
            except ValueError:
                return "ERR invalid range"
            lst = entry.value
            length = len(lst)
            if start < 0:
                start = max(0, length + start)
            if stop < 0:
                stop = length + stop
            if start > stop or start >= length:
                return ""
            return "\n".join(lst[start : stop + 1])

        # --- Counters ---
        if cmd in ("INCR", "DECR"):
            if len(args) != 1:
                return f"ERR usage: {cmd} <key>"
            key = args[0]
            entry = self.index.get_entry(key)
            if entry is None:
                current = 0
            elif entry.entry_type != "string":
                return "ERR wrong type"
            else:
                try:
                    current = int(entry.value)
                except ValueError:
                    return "ERR value is not an integer"
            new_val = current + 1 if cmd == "INCR" else current - 1
            self.index.set_entry(key, str(new_val), entry_type="string")
            self._record_write([cmd, key], persist)
            return str(new_val)

        # --- Management ---
        if cmd == "FLUSHDB":
            self.index.clear()
            self._record_write(["FLUSHDB"], persist)
            return "OK"

        return f"ERR unknown command '{cmd}'"