import tempfile
import unittest
from pathlib import Path

from security_core import VaultError, decrypt_vault, encrypt_path


class VaultCoreTests(unittest.TestCase):
    def test_file_round_trip_and_source_is_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "notes.txt"
            source.write_text("Jarvis secret", encoding="utf-8")
            vault = encrypt_path(source, "correct horse battery staple", "file")
            self.assertTrue(source.exists())
            source.unlink()  # simulate restoring after the user removes the original
            restored = decrypt_vault(vault, "correct horse battery staple")
            self.assertEqual(restored.read_text(encoding="utf-8"), "Jarvis secret")

    def test_folder_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / "Iron Man"
            (folder / "nested").mkdir(parents=True)
            (folder / "nested" / "plans.txt").write_text("classified", encoding="utf-8")
            vault = encrypt_path(folder, "long password", "folder")
            self.assertTrue(folder.is_dir())
            import shutil
            shutil.rmtree(folder)  # originals are preserved by encryption; remove only for restore test
            restored = decrypt_vault(vault, "long password")
            self.assertEqual(
                (restored / "nested" / "plans.txt").read_text(encoding="utf-8"),
                "classified",
            )

    def test_wrong_password_does_not_publish_plaintext(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "secret.txt"
            source.write_text("secret", encoding="utf-8")
            vault = encrypt_path(source, "right password", "file")
            source.unlink()
            with self.assertRaises(VaultError):
                decrypt_vault(vault, "wrong password")
            self.assertFalse((root / "secret.txt").exists())

    def test_existing_destination_is_never_overwritten(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "secret.txt"
            source.write_text("secret", encoding="utf-8")
            vault = encrypt_path(source, "right password", "file")
            with self.assertRaises(FileExistsError):
                decrypt_vault(vault, "right password")
            self.assertEqual(source.read_text(encoding="utf-8"), "secret")


if __name__ == "__main__":
    unittest.main()
