# Copyright (C) 2023 The Qt Company Ltd.
# SPDX-License-Identifier: LicenseRef-Qt-Commercial OR LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only
# Qt-Security score:critical reason:handling-untrusted-data
from __future__ import annotations

import os
import shutil
import zipfile
from pathlib import Path

from pythonforandroid.logger import info
from pythonforandroid.recipe import PythonRecipe

def safe_extractall(zip_ref: zipfile.ZipFile, target_path: Path) -> None:
    """
    Extract all members of zip_ref into target_path, checking that each entry
    resolves inside target_path to prevent path traversal attacks.
    """
    resolved_target = target_path.resolve()
    for member in zip_ref.infolist():
        member_path = (target_path / member.filename).resolve()
        if not member_path.is_relative_to(resolved_target):
            raise RuntimeError(
                f"Refusing to extract '{member.filename}': "
                f"path resolves outside the extraction directory"
            )
        zip_ref.extract(member, target_path)


class PySideRecipe(PythonRecipe):
    version = '6.12.1'
    wheel_path = os.environ.get("JARVIS_PYSIDE_WHEEL", "")
    depends = ["shiboken6"]
    call_hostpython_via_targetpython = False
    install_in_hostpython = False

    def build_arch(self, arch):
        """Unzip the wheel and copy into site-packages of target"""

        if not self.wheel_path or not Path(self.wheel_path).is_file():
            raise RuntimeError("JARVIS_PYSIDE_WHEEL must point to the downloaded Android PySide6 wheel")

        info("Copying libc++_shared.so from SDK to be loaded on startup")
        libcpp_path = f"{self.ctx.ndk.sysroot_lib_dir}/{arch.command_prefix}/libc++_shared.so"
        shutil.copyfile(libcpp_path, Path(self.ctx.get_libs_dir(arch.arch)) / "libc++_shared.so")

        info(f"Installing {self.name} into site-packages")
        with zipfile.ZipFile(self.wheel_path, "r") as zip_ref:
            info("Unzip wheels and copy into {}".format(self.ctx.get_python_install_dir(arch.arch)))
            safe_extractall(zip_ref, Path(self.ctx.get_python_install_dir(arch.arch)))

        lib_dir = Path(f"{self.ctx.get_python_install_dir(arch.arch)}/PySide6/Qt/lib")

        info("Copying Qt libraries to be loaded on startup")
        shutil.copytree(lib_dir, self.ctx.get_libs_dir(arch.arch), dirs_exist_ok=True)
        shutil.copyfile(lib_dir.parent.parent / "libpyside6.abi3.so",
                        Path(self.ctx.get_libs_dir(arch.arch)) / "libpyside6.abi3.so")

          # noqa: E999
        shutil.copyfile(lib_dir.parent.parent / f"QtCore.abi3.so",
                        Path(self.ctx.get_libs_dir(arch.arch)) / "QtCore.abi3.so")
          # noqa: E999
          # noqa: E999
        shutil.copyfile(lib_dir.parent.parent / f"QtGui.abi3.so",
                        Path(self.ctx.get_libs_dir(arch.arch)) / "QtGui.abi3.so")
          # noqa: E999
          # noqa: E999
        shutil.copyfile(lib_dir.parent.parent / f"QtNetwork.abi3.so",
                        Path(self.ctx.get_libs_dir(arch.arch)) / "QtNetwork.abi3.so")
          # noqa: E999
          # noqa: E999
        shutil.copyfile(lib_dir.parent.parent / f"QtQml.abi3.so",
                        Path(self.ctx.get_libs_dir(arch.arch)) / "QtQml.abi3.so")
        # noqa: E999
        shutil.copyfile(lib_dir.parent.parent / "libpyside6qml.abi3.so",
                        Path(self.ctx.get_libs_dir(arch.arch)) / "libpyside6qml.abi3.so")
          # noqa: E999
          # noqa: E999
        shutil.copyfile(lib_dir.parent.parent / f"QtQuickControls2.abi3.so",
                        Path(self.ctx.get_libs_dir(arch.arch)) / "QtQuickControls2.abi3.so")
          # noqa: E999
          # noqa: E999
        # Some official Android wheels ship the Qt Quick Layouts runtime
        # without the optional Python extension binding. Copy it only when present.
        quick_layouts_binding = lib_dir.parent.parent / "QtQuickLayouts.abi3.so"
        if quick_layouts_binding.is_file():
            shutil.copyfile(
                quick_layouts_binding,
                Path(self.ctx.get_libs_dir(arch.arch)) / quick_layouts_binding.name,
            )
        else:
            info("Skipping optional QtQuickLayouts Python binding; Qt runtime libraries were copied from the wheel")
          # noqa: E999
          # noqa: E999

          # noqa: E999

          # noqa: E999
        plugin_path = (lib_dir.parent / "plugins" / "platforms" /
                      f"libplugins_platforms_qtforandroid_{arch.arch}.so")
        if plugin_path.exists():
            shutil.copyfile(plugin_path,
                            (Path(self.ctx.get_libs_dir(arch.arch)) /
                             f"libplugins_platforms_qtforandroid_{arch.arch}.so"))
          # noqa: E999


recipe = PySideRecipe()