"""Open a .jvault folder from the Linux file manager and mount it with FUSE."""
from __future__ import annotations

import argparse
import logging
import os
import shutil
import sys
import threading
from pathlib import Path

from PySide6.QtCore import QUrl, Signal, QObject
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (QApplication, QDialog, QHBoxLayout, QLabel,
                               QLineEdit, QMenu, QMessageBox, QPushButton,
                               QSystemTrayIcon, QVBoxLayout, QStyle)
from PySide6.QtGui import QDesktopServices

from security_core import read_vault_snapshot, write_vault_snapshot
from vault_session import VaultMemoryTree, VaultSession
from vault_fuse import VaultFuseMount

log = logging.getLogger("jarvis.vault.open")


class PasswordDialog(QDialog):
    def __init__(self, vault: Path):
        super().__init__()
        self.setWindowTitle("JARVIS SECURITY — разблокировка")
        self.setModal(True)
        self.setMinimumWidth(390)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(f"Открыть хранилище: {vault.name}"))
        self.password = QLineEdit()
        self.password.setEchoMode(QLineEdit.Password)
        self.password.setPlaceholderText("Введите пароль")
        self.password.returnPressed.connect(self.accept)
        layout.addWidget(self.password)
        buttons = QHBoxLayout()
        cancel = QPushButton("Отмена")
        unlock = QPushButton("Открыть")
        unlock.setDefault(True)
        cancel.clicked.connect(self.reject)
        unlock.clicked.connect(self.accept)
        buttons.addStretch(1)
        buttons.addWidget(cancel)
        buttons.addWidget(unlock)
        layout.addLayout(buttons)
        self.password.setFocus()

    def take_password(self):
        value = self.password.text()
        self.password.clear()
        return value

    def reject(self):
        self.password.clear()
        super().reject()


class VaultApp(QObject):
    locked = Signal(str)

    def __init__(self, app: QApplication, vault: Path, header: dict, password: str, tree: VaultMemoryTree):
        super().__init__()
        self.app, self.vault, self.header, self.password, self.tree = app, vault, header, password, tree
        root = Path.home() / "JarvisVault"
        root.mkdir(parents=True, exist_ok=True)
        self.mountpoint = root / Path(header.get("name") or vault.stem).name
        if self.mountpoint.exists() and any(self.mountpoint.iterdir()):
            raise RuntimeError(f"Папка точки монтирования занята: {self.mountpoint}")
        self.mount = VaultFuseMount(None, self.mountpoint)
        self.session = VaultSession(tree, self._save, self._on_locked, grace_seconds=300, retry_seconds=30)
        self.mount.session = self.session
        self.mount.operations.session = self.session
        self.mount.operations.tree = tree
        self._build_tray()
        self.mount.start()
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.mountpoint)))

    def _save(self, snapshot: bytes):
        write_vault_snapshot(self.vault, self.password, snapshot,
                             str(self.header.get("name") or self.vault.stem),
                             max_bytes=self.tree.max_bytes)

    def _on_locked(self):
        try:
            self.mount.unmount()
        except Exception:
            # Keep the application and its state alive; the session retries.
            raise
        self.password = ""
        self.locked.emit(f"Хранилище сохранено и заблокировано: {self.vault.name}")

    def _build_tray(self):
        self.tray = QSystemTrayIcon(self.app.style().standardIcon(QStyle.SP_DriveHDIcon), self.app)
        self.tray.setToolTip(f"JARVIS Vault: {self.vault.name}")
        menu = QMenu()
        open_action = menu.addAction("Открыть папку хранилища")
        open_action.triggered.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.mountpoint))))
        lock_action = menu.addAction("Сохранить и заблокировать сейчас")
        lock_action.triggered.connect(self._lock_now)
        menu.addSeparator()
        quit_action = menu.addAction("Закрыть менеджер хранилища")
        quit_action.triggered.connect(self._lock_now)
        self.tray.setContextMenu(menu)
        self.tray.show()

    def _lock_now(self):
        try:
            self.session.lock_now()
        except Exception as exc:
            QMessageBox.critical(None, "JARVIS Vault", f"Не удалось сохранить/заблокировать хранилище. Данные оставлены в памяти.\n{exc}")

    def notify_locked(self, message):
        self.tray.hide()
        QMessageBox.information(None, "JARVIS Vault", message)
        self.app.quit()


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("vault", help="Path to .jvault container")
    args = parser.parse_args(argv)
    vault = Path(args.vault).expanduser().resolve(strict=True)
    if vault.suffix.lower() != ".jvault" or not vault.is_file():
        raise SystemExit("Выберите файл .jvault.")
    app = QApplication(sys.argv[:1])
    app.setApplicationName("JARVIS Vault")
    app.setQuitOnLastWindowClosed(False)
    dialog = PasswordDialog(vault)
    if dialog.exec() != QDialog.Accepted:
        return 0
    password = dialog.take_password()
    if not password:
        QMessageBox.warning(None, "JARVIS Vault", "Пароль не может быть пустым.")
        return 1
    try:
        header, payload = read_vault_snapshot(vault, password)
        tree = VaultMemoryTree.from_zip(payload)
        manager = VaultApp(app, vault, header, password, tree)
        manager.locked.connect(manager.notify_locked)
        return app.exec()
    except Exception as exc:
        password = ""
        log.exception("Vault open failed")
        QMessageBox.critical(None, "JARVIS Vault", f"Не удалось открыть хранилище.\n{exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
