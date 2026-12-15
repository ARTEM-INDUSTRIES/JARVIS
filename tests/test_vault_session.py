import time
import unittest

from vault_session import VaultMemoryTree, VaultSession, VaultTreeError


class VaultMemoryTreeTests(unittest.TestCase):
    def test_write_read_and_nested_directories(self):
        tree = VaultMemoryTree()
        tree.mkdir("docs")
        tree.mkdir("docs/private")
        tree.write("docs/private/note.txt", b"secret")
        self.assertEqual(tree.read("docs/private/note.txt"), b"secret")
        self.assertEqual(tree.listdir("docs"), ["private"])

    def test_zip_round_trip_and_path_traversal_rejected(self):
        tree = VaultMemoryTree()
        tree.mkdir("docs")
        tree.write("docs/a.txt", b"hello")
        restored = VaultMemoryTree.from_zip(tree.to_zip())
        self.assertEqual(restored.read("docs/a.txt"), b"hello")
        with self.assertRaises(VaultTreeError):
            tree.write("../escape", b"x")
        with self.assertRaises(VaultTreeError):
            tree.write("/absolute", b"x")
        with self.assertRaises(VaultTreeError):
            tree.write("C:/absolute", b"x")

    def test_memory_limit(self):
        tree = VaultMemoryTree(max_bytes=3)
        tree.write("a", b"123")
        with self.assertRaises(VaultTreeError):
            tree.write("b", b"x")

    def test_session_waits_until_last_handle_closes_then_saves(self):
        saved = []
        locked = []
        tree = VaultMemoryTree()
        tree.write("note.txt", b"before")
        session = VaultSession(tree, saved.append, lambda: locked.append(True),
                               grace_seconds=0.08, retry_seconds=0.02)
        try:
            session.opened()
            time.sleep(0.12)
            self.assertFalse(locked)
            tree.write("note.txt", b"after", truncate=True)
            session.closed_handle()
            time.sleep(0.15)
            self.assertTrue(locked)
            self.assertEqual(len(saved), 1)
            import io, zipfile
            with zipfile.ZipFile(io.BytesIO(saved[0])) as archive:
                self.assertEqual(archive.read("note.txt"), b"after")
            with self.assertRaises(VaultTreeError):
                tree.read("note.txt")
        finally:
            session.close()

    def test_reopen_cancels_pending_lock(self):
        saved = []
        tree = VaultMemoryTree()
        session = VaultSession(tree, saved.append, grace_seconds=0.12)
        try:
            session.opened()
            session.closed_handle()
            time.sleep(0.05)
            session.opened()
            time.sleep(0.12)
            self.assertEqual(saved, [])
            session.closed_handle()
            time.sleep(0.17)
            self.assertEqual(len(saved), 1)
        finally:
            session.close()

    def test_failed_save_does_not_wipe_plaintext(self):
        tree = VaultMemoryTree()
        tree.write("important.txt", b"keep me")
        attempts = []
        def failing_save(snapshot):
            attempts.append(snapshot)
            raise OSError("disk full")
        session = VaultSession(tree, failing_save, grace_seconds=0.04, retry_seconds=0.04)
        try:
            session.opened()
            session.closed_handle()
            time.sleep(0.13)
            self.assertEqual(tree.read("important.txt"), b"keep me")
            self.assertGreaterEqual(len(attempts), 1)
        finally:
            session.close()


if __name__ == "__main__":
    unittest.main()
