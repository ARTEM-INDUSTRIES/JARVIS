import tempfile
import unittest
from pathlib import Path

from security_core import VaultError, read_vault_snapshot, write_vault_snapshot


class VaultSnapshotTests(unittest.TestCase):
    def test_snapshot_is_authenticated_and_round_trips(self):
        with tempfile.TemporaryDirectory() as tmp:
            vault = Path(tmp) / "plans.jvault"
            payload = b"PK snapshot test payload"
            write_vault_snapshot(vault, "strong password", payload, "plans")
            header, restored = read_vault_snapshot(vault, "strong password")
            self.assertEqual(header["name"], "plans")
            self.assertEqual(restored, payload)
            with self.assertRaises(VaultError):
                read_vault_snapshot(vault, "wrong password")

    def test_snapshot_size_limit(self):
        with tempfile.TemporaryDirectory() as tmp:
            vault = Path(tmp) / "plans.jvault"
            write_vault_snapshot(vault, "strong password", b"1234", "plans")
            with self.assertRaises(VaultError):
                read_vault_snapshot(vault, "strong password", max_bytes=3)


if __name__ == "__main__":
    unittest.main()
