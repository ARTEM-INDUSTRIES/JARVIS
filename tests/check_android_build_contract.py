#!/usr/bin/env python3
"""Guard the release workflow against drifting away from the verified Qt Android toolchain."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
script = (ROOT / "android_app/build-apk.sh").read_text(encoding="utf-8")
workflow = (ROOT / ".github/workflows/release.yml").read_text(encoding="utf-8")

required_script = [
    'EXPECTED_PYSIDE="6.12.1"',
    '--ignore-installed "PySide6==$EXPECTED_PYSIDE"',
    'command -v pyside6-android-deploy',
    'JARVIS_ANDROID_REEXEC_FROM_VENV',
    "sys._base_executable",
    "PIP_BREAK_SYSTEM_PACKAGES",
    'sources/pyside-tools/requirements-android.txt',
    "pkginfo tqdm",
    '"packaging==24.1"',
    "/usr/lib/jvm/default",
    'export JAVA_HOME',
    'export PATH="$JAVA_HOME/bin:$PATH"',
    'bin/javac',
    'RECIPE_DIR="$(python3 - "$SPEC"',
    'config.get("buildozer", "recipe_dir", fallback="")',
    "Patching the active python-for-android recipe directory",
    'P4A_RECIPES="$APP_DIR/.buildozer/android/platform/python-for-android/pythonforandroid/recipes"',
    'P4A_RECIPES="$APP_DIR/.buildozer/android/platform/python-for-android/pythonforandroid/recipes"',
    "quick_layouts_binding.is_file()",
    "Could not patch the QtQuickLayouts recipe",
    "env -u VIRTUAL_ENV",
    "pyside6-6.12.1-6.12.1-cp310-abi3-android_aarch64.whl",
    "shiboken6-6.12.1-6.12.1-cp310-abi3-android_aarch64.whl",
    "c6bc0410f327d26508e5ed906ae73b5d0bd665824237a79e7e83eff9da20dae5",
    "4ebb902c62b73b24785f250b307130061b33af685c461a9c087f170af1c29fce",
    "--retry-connrefused",
    "JARVIS_QT_MIRROR_BASES",
    "ftp.fau.de/qtproject/official_releases/QtForPython",
    "ftp.icm.edu.pl/packages/qt/official_releases/QtForPython",
    "--continue-at -",
    "Checksum mismatch from",
    "Could not download a verified",
    "JARVIS_PYSIDE_WHEEL",
    "JARVIS_SHIBOKEN_WHEEL",
    '"$DEPLOY" --config-file',
    "--extra-modules=QuickControls2,QuickLayouts,Network",
]
missing = [item for item in required_script if item not in script]
if missing:
    raise SystemExit("Android build script is missing pinned deploy requirements: " + ", ".join(missing))

spec = (ROOT / "android_app/pysidedeploy.spec").read_text(encoding="utf-8")
if "QuickControls2" not in spec or "QuickLayouts" not in spec:
    raise SystemExit("pysidedeploy.spec must include Qt Quick Controls 2 and Qt Quick Layouts")
if "/home/" in spec:
    raise SystemExit("pysidedeploy.spec must not contain developer-specific absolute paths")

for recipe_path, marker in [
    (ROOT / "android_app/deployment/recipes/PySide6/__init__.py", "JARVIS_PYSIDE_WHEEL"),
    (ROOT / "android_app/deployment/recipes/shiboken6/__init__.py", "JARVIS_SHIBOKEN_WHEEL"),
]:
    recipe = recipe_path.read_text(encoding="utf-8")
    if marker not in recipe or "/home/" in recipe:
        raise SystemExit(f"Android recipe is not portable: {recipe_path}")

required_workflow = [
    "build-android-apk:",
    "bash android_app/build-apk.sh",
    "dist/android/Jarvis-Android-arm64-debug.apk",
    "actions/upload-artifact@v4",
    "needs:\n      - build-linux-appimage\n      - build-windows-exe\n      - build-android-apk",
]
missing = [item for item in required_workflow if item not in workflow]
if missing:
    raise SystemExit("Release workflow is missing Android build steps: " + ", ".join(missing))

print("PASS: Android build uses official PySide6 6.12.1 cp310-abi3 ARM64 wheels")
print("PASS: SHA-256 pins are present for both Android wheels")
print("PASS: GitHub Release workflow executes pyside6-android-deploy and uploads APK")
