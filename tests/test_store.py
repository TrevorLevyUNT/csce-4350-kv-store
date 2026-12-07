"""Unit tests for the persistent key-value store."""

import os
import tempfile
import time
import unittest

from engine import KVEngine


class TestKVStore(unittest.TestCase):
    """Verify core commands, persistence, TTL, transactions, hashes, and lists."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.temp_dir.name, "data.db")
        self.engine = KVEngine(self.db_path)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_set_get_and_last_write_wins(self) -> None:
        self.assertEqual(self.engine.execute_line("SET a 1"), "OK")
        self.assertEqual(self.engine.execute_line("GET a"), "1")
        self.assertEqual(self.engine.execute_line("SET a 2"), "OK")
        self.assertEqual(self.engine.execute_line("GET a"), "2")
        self.assertEqual(self.engine.execute_line("GET missing"), "ERR key not found")

    def test_persistence_across_restart(self) -> None:
        self.engine.execute_line("SET persist_key hello")
        self.engine.execute_line("INCR counter")
        self.engine.execute_line("HSET user name alice")
        self.engine.execute_line("RPUSH items x")

        reloaded = KVEngine(self.db_path)
        self.assertEqual(reloaded.execute_line("GET persist_key"), "hello")
        self.assertEqual(reloaded.execute_line("GET counter"), "1")
        self.assertEqual(reloaded.execute_line("HGET user name"), "alice")
        self.assertEqual(reloaded.execute_line("LRANGE items 0 -1"), "x")

    def test_del_exists_and_flushdb(self) -> None:
        self.engine.execute_line("SET k v")
        self.assertEqual(self.engine.execute_line("EXISTS k"), "1")
        self.assertEqual(self.engine.execute_line("DEL k"), "1")
        self.assertEqual(self.engine.execute_line("EXISTS k"), "0")
        self.engine.execute_line("SET a 1")
        self.engine.execute_line("FLUSHDB")
        self.assertEqual(self.engine.execute_line("GET a"), "ERR key not found")

    def test_mset_mget_and_range(self) -> None:
        self.engine.execute_line("MSET b 2 a 1 c 3")
        self.assertEqual(self.engine.execute_line("MGET a b d"), "1\n2\nnil")
        self.assertEqual(self.engine.execute_line("RANGE a b"), "a\nb\nEND")

    def test_expire_and_ttl(self) -> None:
        self.engine.execute_line("SET temp val")
        self.assertEqual(self.engine.execute_line("TTL temp"), "-1")
        self.assertEqual(self.engine.execute_line("EXPIRE temp 1"), "1")
        time.sleep(1.1)
        self.assertEqual(self.engine.execute_line("GET temp"), "ERR key not found")
        self.assertEqual(self.engine.execute_line("TTL temp"), "-2")

    def test_transactions_commit_and_abort(self) -> None:
        self.engine.execute_line("SET x 10")
        self.engine.execute_line("BEGIN")
        self.engine.execute_line("SET x 20")
        self.engine.execute_line("ABORT")
        self.assertEqual(self.engine.execute_line("GET x"), "10")

        self.engine.execute_line("BEGIN")
        self.engine.execute_line("SET x 30")
        self.engine.execute_line("COMMIT")
        reloaded = KVEngine(self.db_path)
        self.assertEqual(reloaded.execute_line("GET x"), "30")

    def test_hashes_lists_and_counters(self) -> None:
        self.assertEqual(self.engine.execute_line("HSET h f1 v1"), "1")
        self.assertEqual(self.engine.execute_line("HGET h f1"), "v1")
        self.assertEqual(self.engine.execute_line("HGETALL h"), "f1 v1")

        self.engine.execute_line("RPUSH l b")
        self.engine.execute_line("LPUSH l a")
        self.assertEqual(self.engine.execute_line("LRANGE l 0 -1"), "a\nb")
        self.assertEqual(self.engine.execute_line("LPOP l"), "a")
        self.assertEqual(self.engine.execute_line("RPOP l"), "b")

        self.assertEqual(self.engine.execute_line("INCR n"), "1")
        self.assertEqual(self.engine.execute_line("DECR n"), "0")


if __name__ == "__main__":
    unittest.main()