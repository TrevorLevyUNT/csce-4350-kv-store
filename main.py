"""CLI entry point for the persistent key-value store."""

import sys

from engine import KVEngine


def main() -> None:
    """Read commands from STDIN and print responses to STDOUT."""
    engine = KVEngine("data.db")
    for line in sys.stdin:
        if not line.strip():
            continue
        result = engine.execute_line(line)
        if result is None:
            break
        print(result, flush=True)


if __name__ == "__main__":
    main()