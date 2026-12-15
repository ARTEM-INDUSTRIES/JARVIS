import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from security_core import encrypt_path_auto, decrypt_vault_auto, VaultError


class PasswordlessVaultTests(unittest.TestCase):
    def test_folder_round_trip_uses_workspace_key_without_password(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / "Project"
            folder.mkdir()
            (folder / "secret.txt").write_text("Jarvis vault", encoding="utf-8")
            with patch("security_core.Path.home", return_value=root):
                vault = encrypt_path_auto(folder, "folder")
                key_dir = root / "JarvisWorkspace" / ".jarvis_vault_keys"
                self.assertEqual(len(list(key_dir.glob("*.key"))), 1)
                import shutil
                shutil.rmtree(folder)
                restored = decrypt_vault_auto(vault, root / "restored")
                self.assertEqual((restored / "secret.txt").read_text(encoding="utf-8"), "Jarvis vault")

    def test_missing_workspace_key_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / "Project"
            folder.mkdir()
            (folder / "secret.txt").write_text("secret", encoding="utf-8")
            with patch("security_core.Path.home", return_value=root):
                vault = encrypt_path_auto(folder, "folder")
                key_dir = root / "JarvisWorkspace" / ".jarvis_vault_keys"
                for key_file in key_dir.glob("*.key"):
                    key_file.unlink()
                with self.assertRaises(VaultError):
                    decrypt_vault_auto(vault, root / "restored")


if __name__ == "__main__":
    unittest.main()
