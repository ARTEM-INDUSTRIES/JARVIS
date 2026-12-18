from __future__ import annotations

import configparser
from pathlib import Path
import sys

root = Path.cwd()
entry = Path(sys.argv[1] if len(sys.argv) > 1 else "jarvis_ui.py")
if not entry.is_file():
    raise SystemExit(f"Desktop entry point not found: {entry}")

spec = root / "pysidedeploy.spec"
config = configparser.ConfigParser(interpolation=None)
if spec.exists():
    config.read(spec, encoding="utf-8")
else:
    for section in ("app", "python", "qt", "nuitka"):
        config.add_section(section)

for section in ("app", "python", "qt", "nuitka"):
    if not config.has_section(section):
        config.add_section(section)

config["app"]["title"] = "Jarvis"
config["app"]["project_dir"] = str(root)
config["app"]["input_file"] = str(entry.as_posix())
config["app"]["exec_directory"] = "dist"
config["python"]["python_path"] = sys.executable
config["nuitka"]["mode"] = "onefile"

qml_files = []
for candidate in ("ui/qml/Desktop.qml", "ui/qml/Mobile.qml", "android_app/ui/qml/Android.qml"):
    if (root / candidate).is_file():
        qml_files.append(candidate)
config["qt"]["qml_files"] = ",".join(qml_files)

extra = [
    # GitHub Actions is non-interactive; let Nuitka fetch its required Windows dependency scanner.
    "--assume-yes-for-downloads",
    # Skip payload compression to reduce the slow final onefile packaging pass.
    "--onefile-no-compression",
    # Use a unique temporary extraction directory; cached mode requires version metadata
    # (COMPANY/PRODUCT/VERSION), which this project intentionally does not define.
    "--onefile-cache-mode=temporary",
    # Make the MSVC phase observable and avoid oversubscribing hosted runners.
    "--jobs=2",
    "--show-progress",
    "--show-scons",
    "--include-data-dir=ui/qml=ui/qml",
    "--include-data-file=config.yaml=config.yaml",
    "--include-package=torch",
    "--include-package=torchaudio",
]
for folder in ("wakewords", "assets"):
    if (root / folder).is_dir():
        extra.append(f"--include-data-dir={folder}={folder}")
# Nuitka onefile follows static imports automatically. Do not force whole
# package trees here: imports used by Jarvis are already discovered from code.
old = config["nuitka"].get("extra_args", "").split()
for item in extra:
    if item not in old:
        old.append(item)
config["nuitka"]["extra_args"] = " ".join(old)

with spec.open("w", encoding="utf-8") as handle:
    config.write(handle)
print(f"Prepared {spec} with entry point {entry}")
