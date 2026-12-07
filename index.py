"""Custom in-memory key-value index without using Python's built-in dict."""

from dataclasses import dataclass
import time
from typing import Any, List, Optional


@dataclass
class HashField:
    """A single field-value pair inside a hash."""

    field: str
    value: str


class CustomHash:
    """A hash map implemented with a list of HashField entries (no dict)."""

    def __init__(self) -> None:
        self._fields: List[HashField] = []

    def set_field(self, field: str, value: str) -> int:
        """Set a field. Returns 1 if new, 0 if updated."""
        for item in self._fields:
            if item.field == field:
                item.value = value
                return 0
        self._fields.append(HashField(field=field, value=value))
        return 1

    def get_field(self, field: str) -> Optional[str]:
        """Retrieve a field's value, or None if not found."""
        for item in self._fields:
            if item.field == field:
                return item.value
        return None

    def get_all(self) -> List[HashField]:
        """Return all field-value pairs."""
        return list(self._fields)


@dataclass
class Entry:
    """A single key-value record in the index."""

    key: str
    value: Any  # str, CustomHash, or List[str]
    entry_type: str  # "string", "hash", or "list"
    expires_at: Optional[float] = None


class CustomIndex:
    """Linear-scan in-memory index enforcing last-write-wins and lazy TTL."""

    def __init__(self) -> None:
        self._entries: List[Entry] = []

    def _is_expired(self, entry: Entry) -> bool:
        return entry.expires_at is not None and time.time() >= entry.expires_at

    def _find_index(self, key: str) -> Optional[int]:
        """Find a key's position, lazily removing it if expired."""
        for i, entry in enumerate(self._entries):
            if entry.key == key:
                if self._is_expired(entry):
                    self._entries.pop(i)
                    return None
                return i
        return None

    def get_entry(self, key: str) -> Optional[Entry]:
        """Return the active Entry for a key, or None if missing/expired."""
        idx = self._find_index(key)
        return self._entries[idx] if idx is not None else None

    def set_entry(
        self,
        key: str,
        value: Any,
        entry_type: str = "string",
        expires_at: Optional[float] = None,
    ) -> None:
        """Insert or overwrite a key (last-write-wins)."""
        idx = self._find_index(key)
        new_entry = Entry(
            key=key,
            value=value,
            entry_type=entry_type,
            expires_at=expires_at,
        )
        if idx is not None:
            self._entries[idx] = new_entry
        else:
            self._entries.append(new_entry)

    def delete(self, key: str) -> bool:
        """Delete a key. Returns True if it existed, False otherwise."""
        idx = self._find_index(key)
        if idx is not None:
            self._entries.pop(idx)
            return True
        return False

    def exists(self, key: str) -> bool:
        """Return True if the key exists and is not expired."""
        return self._find_index(key) is not None

    def set_expiration(self, key: str, expires_at: float) -> bool:
        """Set an absolute Unix expiration timestamp on an existing key."""
        entry = self.get_entry(key)
        if entry is None:
            return False
        entry.expires_at = expires_at
        return True

    def get_ttl(self, key: str) -> int:
        """Return remaining TTL in seconds, -1 if no TTL, -2 if missing."""
        entry = self.get_entry(key)
        if entry is None:
            return -2
        if entry.expires_at is None:
            return -1
        remaining = int(entry.expires_at - time.time())
        return max(0, remaining)

    def range_keys(self, start: str, end: str) -> List[str]:
        """Return active keys in lexicographical range [start, end]."""
        active_keys: List[str] = []
        # Iterate over a copy so we can safely remove expired entries
        for entry in list(self._entries):
            if self._is_expired(entry):
                self._entries.remove(entry)
            elif start <= entry.key <= end:
                active_keys.append(entry.key)
        active_keys.sort()
        return active_keys

    def clear(self) -> None:
        """Remove all entries (used by FLUSHDB)."""
        self._entries.clear()