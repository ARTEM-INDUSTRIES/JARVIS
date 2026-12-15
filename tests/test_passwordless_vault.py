import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from security_core import encrypt_path_auto, decrypt_vault_auto, VaultError


class PasswordlessVaultTests(unittest.TestCase):
    def test_folder_round_trip_uses_os_keyring_without_password(self):
        credentials = {}

        def store(service, username, password):
            credentials[(service, username)] = password

        def retrieve(service, username):
            return credentials.get((service, username))

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / "Project"
            folder.mkdir()
            (folder / "secret.txt").write_text("Jarvis vault", encoding="utf-8")
            with patch("security_core.keyring.set_password", side_effect=store), patch(
                "security_core.keyring.get_password", side_effect=retrieve
            ):
                vault = encrypt_path_auto(folder, "folder")
                self.assertTrue(folder.exists())
                import shutil
                shutil.rmtree(folder)
                restored = decrypt_vault_auto(vault, root / "restored")
                self.assertEqual((restored / "secret.txt").read_text(encoding="utf-8"), "Jarvis vault")

    def test_missing_os_key_fails_closed(self):
        credentials = {}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / "Project"
            folder.mkdir()
            (folder / "secret.txt").write_text("secret", encoding="utf-8")
            with patch("security_core.keyring.set_password", side_effect=lambda *a: None), patch(
                "security_core.keyring.get_password", return_value=None
            ):
                vault = encrypt_path_auto(folder, "folder")
                with self.assertRaises(VaultError):
                    decrypt_vault_auto(vault, root / "restored")


if __name__ == "__main__":
    unittest.main()
