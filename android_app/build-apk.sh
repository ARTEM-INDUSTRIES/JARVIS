#!/usr/bin/env bash
set -euo pipefail

# The Android deploy chain (python-for-android/Buildozer) invokes pip with
# --user, which pip deliberately rejects inside any virtualenv. If the user
# starts this script from .venv, transparently re-exec the build with that
# environment's base interpreter and with the venv's bin directory removed
# from PATH. The caller's interactive shell remains untouched.
if [[ -f /etc/arch-release ]]; then
  export PIP_BREAK_SYSTEM_PACKAGES="${PIP_BREAK_SYSTEM_PACKAGES:-1}"
fi

if [[ -n "${VIRTUAL_ENV:-}" && "${JARVIS_ANDROID_REEXEC_FROM_VENV:-0}" != "1" ]]; then
  VENV_BIN="${VIRTUAL_ENV%/}/bin"
  VENV_PYTHON="$VENV_BIN/python"
  [[ -x "$VENV_PYTHON" ]] || VENV_PYTHON="$VENV_BIN/python3"
  [[ -x "$VENV_PYTHON" ]] || {
    echo "ERROR: Cannot find Python inside active virtualenv: $VIRTUAL_ENV" >&2
    exit 1
  }

  BASE_PYTHON="$("$VENV_PYTHON" -c 'import sys; print(sys._base_executable)')"
  [[ -x "$BASE_PYTHON" ]] || {
    echo "ERROR: Cannot resolve the base Python for virtualenv: $VIRTUAL_ENV" >&2
    exit 1
  }

  CLEAN_PATH=""
  IFS=: read -r -a PATH_PARTS <<< "${PATH:-}"
  for path_entry in "${PATH_PARTS[@]}"; do
    [[ "$path_entry" == "$VENV_BIN" ]] && continue
    [[ -n "$path_entry" ]] || continue
    if [[ -z "$CLEAN_PATH" ]]; then
      CLEAN_PATH="$path_entry"
    else
      CLEAN_PATH="$CLEAN_PATH:$path_entry"
    fi
  done

  echo "Android build: detected active virtualenv; using base Python: $BASE_PYTHON"
  exec env -u VIRTUAL_ENV -u VIRTUAL_ENV_PROMPT -u PYTHONHOME -u PYTHONPATH \
    JARVIS_ANDROID_REEXEC_FROM_VENV=1 \
    JARVIS_ANDROID_HOST_PYTHON="${JARVIS_ANDROID_HOST_PYTHON:-$BASE_PYTHON}" \
    JARVIS_ANDROID_PYTHON="$BASE_PYTHON" \
    PATH="$CLEAN_PATH" \
    bash "$0" "$@"
fi

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT="$(dirname "$APP_DIR")"
EXPECTED_PYSIDE="6.12.1"
ABI="aarch64"
HOST_PYTHON="${JARVIS_ANDROID_HOST_PYTHON:-python3}"
PY="${JARVIS_ANDROID_PYTHON:-$HOST_PYTHON}"
export PATH="$HOME/.local/bin:$PATH"

fail() { echo "ERROR: $*" >&2; exit 1; }

command -v "$PY" >/dev/null 2>&1 || fail "Host Python not found: $PY"
PY="$(command -v "$PY")"
export JARVIS_ANDROID_HOST_PYTHON="$PY"
# PEP 668 blocks pip --user on externally managed distro Python installations.
if "$PY" -c 'import sysconfig; from pathlib import Path; raise SystemExit(0 if (Path(sysconfig.get_path("stdlib")) / "EXTERNALLY-MANAGED").is_file() else 1)' 2>/dev/null; then
  export PIP_BREAK_SYSTEM_PACKAGES="${PIP_BREAK_SYSTEM_PACKAGES:-1}"
fi
PY_VERSION="$("$PY" -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')"
PY_MAJOR="${PY_VERSION%%.*}"
PY_MINOR="${PY_VERSION#*.}"
[[ "$PY_MAJOR" -eq 3 && "$PY_MINOR" -ge 10 && "$PY_MINOR" -le 14 ]] || fail "Host Python 3.10–3.14 required; found $PY_VERSION."
PYSIDE_VERSION="$("$PY" -c 'from importlib.metadata import version; print(version("PySide6"))' 2>/dev/null || true)"
"$PY" -m pip install --user --upgrade pip
"$PY" -m pip install --user --disable-pip-version-check -r "$APP_DIR/requirements-android.txt"
PYSIDE_VERSION="$("$PY" -c 'from importlib.metadata import version; print(version("PySide6"))')"
[[ "$PYSIDE_VERSION" == "$EXPECTED_PYSIDE" ]] || fail "Expected host PySide6 $EXPECTED_PYSIDE; found ${PYSIDE_VERSION:-not installed}."

# PySide6 deploy has an additional upstream requirements file.
PYSIDE_PACKAGE_DIR="$("$PY" -c 'import PySide6; from pathlib import Path; print(Path(next(iter(PySide6.__path__))))')"
PYSIDE_DEPLOY_REQUIREMENTS="$PYSIDE_PACKAGE_DIR/scripts/requirements-android.txt"
[[ -f "$PYSIDE_DEPLOY_REQUIREMENTS" ]] || fail "PySide6 Android deploy requirements not found: $PYSIDE_DEPLOY_REQUIREMENTS"
"$PY" -m pip install --user --disable-pip-version-check -r "$PYSIDE_DEPLOY_REQUIREMENTS"

DEPLOY="$(command -v pyside6-android-deploy || true)"
[[ -n "$DEPLOY" && -x "$DEPLOY" ]] || fail "pyside6-android-deploy is missing from PATH. Install PySide6==$EXPECTED_PYSIDE with --user."

# Qt's sdkmanager requires JAVA_HOME. Arch Linux intentionally does not
# export it by default, so prefer its managed /usr/lib/jvm/default symlink.
# Require javac as well as java: a JRE alone is not enough for this toolchain.
if [[ -z "${JAVA_HOME:-}" ]]; then
  for candidate in /usr/lib/jvm/default /usr/lib/jvm/java-17-openjdk; do
    if [[ -x "$candidate/bin/java" && -x "$candidate/bin/javac" ]]; then
      JAVA_HOME="$candidate"
      break
    fi
  done
fi
if [[ -z "${JAVA_HOME:-}" ]] && command -v javac >/dev/null 2>&1; then
  JAVAC_REAL="$(readlink -f "$(command -v javac)")"
  JAVA_HOME="$(dirname "$(dirname "$JAVAC_REAL")")"
fi
if [[ -z "${JAVA_HOME:-}" || ! -x "$JAVA_HOME/bin/java" || ! -x "$JAVA_HOME/bin/javac" ]]; then
  fail "A full JDK 17+ (java and javac) is required. On Arch Linux install it with: sudo pacman -S jdk17-openjdk; then select it with: sudo archlinux-java set java-17-openjdk"
fi
export JAVA_HOME
export PATH="$JAVA_HOME/bin:$PATH"
JAVA_MAJOR="$("$JAVA_HOME/bin/java" -version 2>&1 | sed -n 's/.*version \"\([0-9][0-9]*\).*/\1/p' | head -1)"
[[ -n "$JAVA_MAJOR" && "$JAVA_MAJOR" -ge 17 ]] || fail "JDK 17+ is required at JAVA_HOME=$JAVA_HOME; found Java ${JAVA_MAJOR:-unknown}."
for cmd in git curl sha256sum unzip; do command -v "$cmd" >/dev/null 2>&1 || fail "Missing command: $cmd"; done

[[ -f "$APP_DIR/main.py" && -f "$APP_DIR/android_backend.py" && -f "$APP_DIR/ui/qml/Android.qml" ]] || fail "Android app is incomplete. Required: main.py, android_backend.py, ui/qml/Android.qml."
[[ -f "$APP_DIR/pysidedeploy.spec" ]] || fail "Missing pysidedeploy.spec."

# Build dependencies are installed from android_app/requirements-android.txt above.


# Official Qt for Python Android wheels, pinned by SHA-256.
WHEEL_DIR="$HOME/.cache/jarvis/android-wheels/$EXPECTED_PYSIDE/$ABI"
mkdir -p "$WHEEL_DIR"
PYSIDE_WHEEL="$WHEEL_DIR/pyside6-6.12.1-6.12.1-cp310-abi3-android_aarch64.whl"
SHIBOKEN_WHEEL="$WHEEL_DIR/shiboken6-6.12.1-6.12.1-cp310-abi3-android_aarch64.whl"
BASE="https://download.qt.io/official_releases/QtForPython"
# Official Qt mirror selected by Qt's mirror directory. Keep the official
# origin first, then fall back to the Finnish mirror if download.qt.io is
# unreachable from the build host.
MIRROR_BASE="https://mirror.download.org/qtproject/official_releases/QtForPython"
PYSIDE_SHA="c6bc0410f327d26508e5ed906ae73b5d0bd665824237a79e7e83eff9da20dae5"
SHIBOKEN_SHA="4ebb902c62b73b24785f250b307130061b33af685c461a9c087f170af1c29fce"

fetch_verify() {
  local relative_path="$1" out="$2" expected="$3" actual url base downloaded=0
  if [[ -s "$out" ]]; then
    actual="$(sha256sum "$out" | awk '{print $1}')"
    if [[ "$actual" == "$expected" ]]; then
      echo "Using cached and verified $(basename "$out")"
      return 0
    fi
    echo "Cached file failed SHA-256; removing: $out" >&2
    rm -f "$out"
  fi

  rm -f "$out.tmp"
  for base in "$BASE" "$MIRROR_BASE"; do
    url="$base/$relative_path"
    echo "Downloading $(basename "$out") from $url ..."
    if curl --fail --location --silent --show-error \
        --retry 3 --retry-all-errors --connect-timeout 20 \
        --output "$out.tmp" "$url"; then
      actual="$(sha256sum "$out.tmp" | awk '{print $1}')"
      if [[ "$actual" == "$expected" ]]; then
        mv "$out.tmp" "$out"
        downloaded=1
        break
      fi
      echo "SHA-256 mismatch from $url; trying next source." >&2
      rm -f "$out.tmp"
    else
      echo "Download failed from $url; trying next source." >&2
      rm -f "$out.tmp"
    fi
  done

  [[ "$downloaded" -eq 1 ]] || fail "Could not download a verified $(basename "$out") from the official Qt origin or configured mirror."
  echo "SHA-256 OK: $(basename "$out")"
}
fetch_verify "pyside6/$(basename "$PYSIDE_WHEEL")" "$PYSIDE_WHEEL" "$PYSIDE_SHA"
fetch_verify "shiboken6/$(basename "$SHIBOKEN_WHEEL")" "$SHIBOKEN_WHEEL" "$SHIBOKEN_SHA"

# Qt's official helper provisions the SDK and NDK r28c into ~/.pyside6-android-deploy.
# It is safe to rerun: previously downloaded packages are reused.
SETUP="$HOME/.cache/jarvis/pyside-setup-6.12"
SETUP_VENV="$SETUP/.venv"
if [[ ! -d "$SETUP/.git" ]]; then
  mkdir -p "$(dirname "$SETUP")"
  git clone --depth 1 --branch 6.12 https://code.qt.io/pyside/pyside-setup.git "$SETUP"
fi
[[ -x "$SETUP_VENV/bin/python" ]] || "$PY" -m venv "$SETUP_VENV"
"$SETUP_VENV/bin/python" -m pip install --disable-pip-version-check --upgrade pip
"$SETUP_VENV/bin/python" -m pip install --disable-pip-version-check \
  -r "$SETUP/requirements.txt" \
  -r "$SETUP/tools/cross_compile_android/requirements.txt"
echo "Provisioning Android SDK and NDK through the Qt helper ..."
(cd "$SETUP" && "$SETUP_VENV/bin/python" tools/cross_compile_android/main.py \
  --download-only --skip-update --auto-accept-license)

# Buildozer otherwise selects the newest SDK Build-Tools package from the
# repository index. A preview such as 38.0.0rc1 may be listed before it is
# available through the installed sdkmanager channel. Ensure a stable
# Build-Tools package exists and prevent Buildozer from auto-updating the SDK.
SDK_ROOT="$HOME/.pyside6_android_deploy/android-sdk"
SDKMANAGER=""
for candidate in \
  "$SDK_ROOT/cmdline-tools/latest/bin/sdkmanager" \
  "$SDK_ROOT/cmdline-tools/bin/sdkmanager" \
  "$SDK_ROOT/tools/bin/sdkmanager"; do
  if [[ -x "$candidate" ]]; then
    SDKMANAGER="$candidate"
    break
  fi
done
[[ -n "$SDKMANAGER" ]] || fail "Android sdkmanager not found under $SDK_ROOT."
STABLE_BUILD_TOOLS=""
if [[ -d "$SDK_ROOT/build-tools" ]]; then
  STABLE_BUILD_TOOLS="$(find "$SDK_ROOT/build-tools" -mindepth 1 -maxdepth 1 -type d -printf '%f\n' | grep -E '^[0-9]+\.[0-9]+\.[0-9]+$' | sort -V | tail -1 || true)"
fi
if [[ -z "$STABLE_BUILD_TOOLS" ]]; then
  echo "No stable Android Build-Tools found; installing 35.0.0 ..."
  "$SDKMANAGER" --sdk_root="$SDK_ROOT" "build-tools;35.0.0"
  [[ -d "$SDK_ROOT/build-tools/35.0.0" ]] || fail "Android Build-Tools 35.0.0 installation did not complete."
  STABLE_BUILD_TOOLS="35.0.0"
fi
echo "Using stable Android Build-Tools $STABLE_BUILD_TOOLS (preview auto-update disabled)."

# Point deployment at the toolchain provisioned for this runner/user.
"$PY" - "$APP_DIR/pysidedeploy.spec" "$HOME/.pyside6_android_deploy" "$APP_DIR" <<'PATCH_DEPLOY_PATHS'
from configparser import ConfigParser
from pathlib import Path
import sys

spec, toolchain_root, app_dir = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
config = ConfigParser(interpolation=None)
config.read(spec, encoding="utf-8")
if not config.has_section("buildozer"):
    config.add_section("buildozer")
buildozer = config["buildozer"]
buildozer["ndk_path"] = str(toolchain_root / "android-ndk" / "android-ndk-r28c")
buildozer["sdk_path"] = str(toolchain_root / "android-sdk")
buildozer["recipe_dir"] = str(app_dir / "deployment" / "recipes")
buildozer["jars_dir"] = str(app_dir / "deployment" / "jar" / "PySide6" / "jar")
with spec.open("w", encoding="utf-8") as stream:
    config.write(stream)
print(f"Using Android SDK/NDK provisioned under {toolchain_root}")
PATCH_DEPLOY_PATHS

# Intercept the deploy tool's Buildozer invocation so the Android application
# metadata is deterministic (package id, portrait, INTERNET permission, API levels).
WRAPPER_DIR="$HOME/.cache/jarvis/android-build-tools"
mkdir -p "$WRAPPER_DIR"
cat > "$WRAPPER_DIR/buildozer" <<'WRAPPER'
#!/usr/bin/env bash
set -euo pipefail
SPEC="$PWD/buildozer.spec"
REAL_BUILDOZER="${JARVIS_REAL_BUILDOZER:-}"
HOST_PYTHON="${JARVIS_ANDROID_HOST_PYTHON:-python3}"
if [[ -z "$REAL_BUILDOZER" || ! -x "$REAL_BUILDOZER" ]]; then
  echo "Real Buildozer executable not found: $REAL_BUILDOZER" >&2
  exit 127
fi
if [[ -f "$SPEC" ]]; then
  "$HOST_PYTHON" - "$SPEC" <<'PATCH'
from configparser import ConfigParser
from pathlib import Path
import sys
p = Path(sys.argv[1])
config = ConfigParser(interpolation=None)
config.read(p, encoding="utf-8")
if not config.has_section("app"):
    config.add_section("app")
app = config["app"]
app["title"] = "Jarvis"
app["package.name"] = "jarvis"
app["package.domain"] = "org.jarvis"
app["orientation"] = "portrait"
app["android.api"] = "35"
app["android.minapi"] = "28"
# Qt's SDK helper has already provisioned the SDK; don't let Buildozer
# select an unavailable preview package such as build-tools;38.0.0rc1.
app["android.skip_update"] = "True"
app["android.accept_sdk_license"] = "True"
perms = [x.strip() for x in app.get("android.permissions", "").split(",") if x.strip()]
if "INTERNET" not in perms:
    perms.append("INTERNET")
app["android.permissions"] = ",".join(perms)
exts = [x.strip() for x in app.get("source.include_exts", "py,png,jpg,kv,atlas").split(",") if x.strip()]
for ext in ("qml", "js", "json", "svg", "webp", "ttf", "otf", "txt"):
    if ext not in exts:
        exts.append(ext)
app["source.include_exts"] = ",".join(exts)
with p.open("w", encoding="utf-8") as f:
    config.write(f)
print("Prepared Jarvis Buildozer metadata: org.jarvis.jarvis, portrait, INTERNET")
PATCH
fi

# Qt 6.12's Android wheel contains the Qt Quick Layouts runtime library,
# but can omit the optional Python QtQuickLayouts.abi3.so binding. The
# python-for-android recipe currently tries to copy that binding unconditionally.
# Patch both the dynamically generated local recipe and the checked-out p4a
# recipe. The latter is the recipe that some p4a versions actually import.
RECIPE_DIR="$("$PY" - "$SPEC" <<'GET_RECIPE_DIR'
from configparser import ConfigParser
from pathlib import Path
import sys

spec = Path(sys.argv[1]).resolve()
config = ConfigParser(interpolation=None)
config.read(spec, encoding="utf-8")
value = config.get("buildozer", "recipe_dir", fallback="").strip()
if value:
    recipe_dir = Path(value).expanduser()
    if not recipe_dir.is_absolute():
        recipe_dir = spec.parent / recipe_dir
    print(recipe_dir.resolve())
GET_RECIPE_DIR
)"
[[ -n "$RECIPE_DIR" && -d "$RECIPE_DIR" ]] || {
  echo "Could not resolve the generated Buildozer [buildozer] recipe_dir from $SPEC" >&2
  exit 1
}
echo "Patching the active python-for-android recipe directory: $RECIPE_DIR"
P4A_RECIPES="$APP_DIR/.buildozer/android/platform/python-for-android/pythonforandroid/recipes"
"$PY" - "$RECIPE_DIR" "$P4A_RECIPES" <<'PATCH_RECIPE'
from pathlib import Path
import re
import sys

roots = [Path(arg) for arg in sys.argv[1:]]
pattern = re.compile(
    r'''(?m)^(?P<indent>[ \t]*)shutil\.copyfile\(\s*
        lib_dir\.parent\.parent\s*/\s*f?["']QtQuickLayouts\.abi3\.so["']\s*,
        \s*Path\(self\.ctx\.get_libs_dir\(arch\.arch\)\)\s*/\s*f?["']QtQuickLayouts\.abi3\.so["']
        \s*\)''',
    re.VERBOSE,
)
replacement = (
    "{indent}quick_layouts_binding = lib_dir.parent.parent / 'QtQuickLayouts.abi3.so'\n"
    "{indent}if quick_layouts_binding.is_file():\n"
    "{indent}    shutil.copyfile(\n"
    "{indent}        quick_layouts_binding,\n"
    "{indent}        Path(self.ctx.get_libs_dir(arch.arch)) / quick_layouts_binding.name,\n"
    "{indent}    )\n"
    "{indent}else:\n"
    "{indent}    info('Skipping optional QtQuickLayouts Python binding; Qt runtime libraries were copied from the wheel')"
)

patched = []
already_patched = []
searched = []
for root in roots:
    if not root.is_dir():
        continue
    for recipe in root.rglob("__init__.py"):
        try:
            source = recipe.read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            continue
        if "QtQuickLayouts.abi3.so" not in source:
            continue
        searched.append(str(recipe))
        # Do not trust a marker comment/variable alone: a cached or locally
        # modified recipe can contain both a guard and an older unconditional
        # copy. Always remove the unconditional copy wherever it occurs.
        updated, count = pattern.subn(
            lambda match: replacement.format(indent=match.group("indent")),
            source,
        )
        if count:
            recipe.write_text(updated, encoding="utf-8")
            source = updated
            patched.append(str(recipe))

        # Buildozer/p4a caches recipe bytecode between runs. Remove it so the
        # interpreter cannot execute an older compiled version of this recipe.
        has_guard = "quick_layouts_binding.is_file()" in source
        has_unconditional = bool(re.search(
            r"(?s)shutil\.copyfile\(\s*lib_dir\.parent\.parent\s*/\s*f?['\"]QtQuickLayouts\.abi3\.so['\"]",
            source,
        ))
        if has_guard and not has_unconditional:
            already_patched.append(str(recipe))
            for cache_dir in recipe.parent.rglob("__pycache__"):
                import shutil
                shutil.rmtree(cache_dir, ignore_errors=True)
        else:
            raise SystemExit(
                f"QtQuickLayouts recipe is not safely guarded: {recipe}; "
                f"patched={count}, guard={has_guard}, unconditional={has_unconditional}"
            )

if not patched and not already_patched:
    raise SystemExit(
        "Could not patch the QtQuickLayouts recipe. Searched roots: "
        + ", ".join(str(root) for root in roots)
        + "; matching recipes found: "
        + (", ".join(searched) or "none")
        + ". Refusing to continue with the known unconditional copy."
    )

for recipe in patched:
    print(f"Patched optional QtQuickLayouts binding copy: {recipe}")
for recipe in already_patched:
    print(f"QtQuickLayouts binding copy already guarded: {recipe}")
PATCH_RECIPE

exec "$REAL_BUILDOZER" "$@"
WRAPPER
chmod +x "$WRAPPER_DIR/buildozer"
export JARVIS_REAL_BUILDOZER="$(command -v buildozer || true)"
export PATH="$WRAPPER_DIR:$HOME/.local/bin:$PATH"

if grep -Eiq '(^|[[:space:]])(from[[:space:]]+brain[[:space:]]+import|import[[:space:]]+(sounddevice|faster_whisper|piper))' "$APP_DIR/main.py" "$APP_DIR/android_backend.py"; then
  fail "Desktop-only audio/Brain dependency found in the Android entry point or backend."
fi

cd "$APP_DIR"

# pyside6-android-deploy invokes Buildozer as "python -m buildozer", which
# bypasses the executable wrapper above. Therefore patch and invalidate the
# recipe cache here, before the deploy tool imports python-for-android recipes.
"$PY" - "$APP_DIR/deployment/recipes" "$APP_DIR/.buildozer/android/platform/python-for-android/pythonforandroid/recipes" <<'PATCH_ACTIVE_RECIPES'
from pathlib import Path
import re
import shutil
import sys

roots = [Path(arg) for arg in sys.argv[1:]]
copy_pattern = re.compile(
    r'''(?m)^(?P<indent>[ \t]*)shutil\.copyfile\(\s*
        lib_dir\.parent\.parent\s*/\s*f?["']QtQuickLayouts\.abi3\.so["']\s*,
        \s*Path\(self\.ctx\.get_libs_dir\(arch\.arch\)\)\s*/\s*f?["']QtQuickLayouts\.abi3\.so["']
        \s*\)''',
    re.VERBOSE,
)
replacement = (
    "{indent}quick_layouts_binding = lib_dir.parent.parent / 'QtQuickLayouts.abi3.so'\n"
    "{indent}if quick_layouts_binding.is_file():\n"
    "{indent}    shutil.copyfile(\n"
    "{indent}        quick_layouts_binding,\n"
    "{indent}        Path(self.ctx.get_libs_dir(arch.arch)) / quick_layouts_binding.name,\n"
    "{indent}    )\n"
    "{indent}else:\n"
    "{indent}    info('Skipping optional QtQuickLayouts Python binding; Qt runtime libraries were copied from the wheel')"
)
found = 0
for root in roots:
    if not root.is_dir():
        continue
    for recipe in root.rglob("__init__.py"):
        try:
            source = recipe.read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            continue
        if "QtQuickLayouts.abi3.so" not in source:
            continue
        source, count = copy_pattern.subn(
            lambda match: replacement.format(indent=match.group("indent")),
            source,
        )
        if "quick_layouts_binding.is_file()" not in source or re.search(
            r"shutil\.copyfile\(\s*lib_dir\.parent\.parent\s*/\s*f?['\"]QtQuickLayouts\.abi3\.so['\"]",
            source,
        ):
            raise SystemExit(f"Unsafe QtQuickLayouts recipe remains: {recipe}")
        # Always rewrite the source and clear bytecode so stale same-size/same-
        # timestamp pyc files cannot restore the old unconditional copy.
        recipe.write_text(source, encoding="utf-8")
        for cache_dir in recipe.parent.rglob("__pycache__"):
            shutil.rmtree(cache_dir, ignore_errors=True)
        print(f"Verified active QtQuickLayouts recipe (replacements={count}): {recipe}")
        found += 1
if not found:
    raise SystemExit("No QtQuickLayouts recipe found before Android deploy; refusing to build.")
PATCH_ACTIVE_RECIPES

"$PY" -m py_compile main.py android_backend.py
"$DEPLOY" --config-file "$APP_DIR/pysidedeploy.spec" \
  --name Jarvis \
  --wheel-pyside="$PYSIDE_WHEEL" \
  --wheel-shiboken="$SHIBOKEN_WHEEL" \
  --extra-modules=QuickControls2,QuickLayouts,Network \
  --force \
  --keep-deployment-files \
  --verbose

APK="$(find "$APP_DIR" -type f -name '*.apk' -printf '%T@ %p\n' 2>/dev/null | sort -nr | head -1 | cut -d' ' -f2-)"
if [[ -z "$APK" ]]; then
  APK="$(find "$PROJECT" -maxdepth 6 -type f -name '*.apk' -printf '%T@ %p\n' 2>/dev/null | sort -nr | head -1 | cut -d' ' -f2-)"
fi
[[ -n "$APK" && -f "$APK" ]] || fail "pyside6-android-deploy completed without an APK. See the deployment log above."

OUT_DIR="$PROJECT/dist/android"
mkdir -p "$OUT_DIR"
OUT="$OUT_DIR/Jarvis-Android-arm64-debug.apk"
cp -f "$APK" "$OUT"
unzip -t "$OUT" >/dev/null || fail "APK ZIP integrity check failed."
echo
echo "[OK] APK ready: $OUT"
sha256sum "$OUT"
if command -v adb >/dev/null 2>&1; then
  echo "Install on a connected device with: adb install -r '$OUT'"
fi
 | sort -V | tail -1 || true)"
fi
if [[ -z "$STABLE_BUILD_TOOLS" ]]; then
  echo "No stable Android Build-Tools found; installing 35.0.0 ..."
  "$SDKMANAGER" --sdk_root="$SDK_ROOT" "build-tools;35.0.0"
  [[ -d "$SDK_ROOT/build-tools/35.0.0" ]] || fail "Android Build-Tools 35.0.0 installation did not complete."
  STABLE_BUILD_TOOLS="35.0.0"
fi
echo "Using stable Android Build-Tools $STABLE_BUILD_TOOLS (preview auto-update disabled)."

# pysidedeploy.spec can contain absolute SDK/NDK paths from another machine.
# Point deployment at the toolchain provisioned for this runner/user.
"$PY" - "$APP_DIR/pysidedeploy.spec" "$HOME/.pyside6_android_deploy" "$APP_DIR" <<'PATCH_DEPLOY_PATHS'
from configparser import ConfigParser
from pathlib import Path
import sys

spec, toolchain_root, app_dir = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
config = ConfigParser(interpolation=None)
config.read(spec, encoding="utf-8")
if not config.has_section("buildozer"):
    config.add_section("buildozer")
buildozer = config["buildozer"]
buildozer["ndk_path"] = str(toolchain_root / "android-ndk" / "android-ndk-r28c")
buildozer["sdk_path"] = str(toolchain_root / "android-sdk")
buildozer["recipe_dir"] = str(app_dir / "deployment" / "recipes")
buildozer["jars_dir"] = str(app_dir / "deployment" / "jar" / "PySide6" / "jar")
with spec.open("w", encoding="utf-8") as stream:
    config.write(stream)
print(f"Using Android SDK/NDK provisioned under {toolchain_root}")
PATCH_DEPLOY_PATHS

# Intercept the deploy tool's Buildozer invocation so the Android application
# metadata is deterministic (package id, portrait, INTERNET permission, API levels).
WRAPPER_DIR="$HOME/.cache/jarvis/android-build-tools"
mkdir -p "$WRAPPER_DIR"
cat > "$WRAPPER_DIR/buildozer" <<'WRAPPER'
#!/usr/bin/env bash
set -euo pipefail
SPEC="$PWD/buildozer.spec"
REAL_BUILDOZER="${JARVIS_REAL_BUILDOZER:-}"
HOST_PYTHON="${JARVIS_ANDROID_HOST_PYTHON:-python3}"
if [[ -z "$REAL_BUILDOZER" || ! -x "$REAL_BUILDOZER" ]]; then
  echo "Real Buildozer executable not found: $REAL_BUILDOZER" >&2
  exit 127
fi
if [[ -f "$SPEC" ]]; then
  "$HOST_PYTHON" - "$SPEC" <<'PATCH'
from configparser import ConfigParser
from pathlib import Path
import sys
p = Path(sys.argv[1])
config = ConfigParser(interpolation=None)
config.read(p, encoding="utf-8")
if not config.has_section("app"):
    config.add_section("app")
app = config["app"]
app["title"] = "Jarvis"
app["package.name"] = "jarvis"
app["package.domain"] = "org.jarvis"
app["orientation"] = "portrait"
app["android.api"] = "35"
app["android.minapi"] = "28"
perms = [x.strip() for x in app.get("android.permissions", "").split(",") if x.strip()]
if "INTERNET" not in perms:
    perms.append("INTERNET")
app["android.permissions"] = ",".join(perms)
exts = [x.strip() for x in app.get("source.include_exts", "py,png,jpg,kv,atlas").split(",") if x.strip()]
for ext in ("qml", "js", "json", "svg", "webp", "ttf", "otf", "txt"):
    if ext not in exts:
        exts.append(ext)
app["source.include_exts"] = ",".join(exts)
with p.open("w", encoding="utf-8") as f:
    config.write(f)
print("Prepared Jarvis Buildozer metadata: org.jarvis.jarvis, portrait, INTERNET")
PATCH
fi

# Qt 6.12's Android wheel contains the Qt Quick Layouts runtime library,
# but can omit the optional Python QtQuickLayouts.abi3.so binding. The
# python-for-android recipe currently tries to copy that binding unconditionally.
# Patch both the dynamically generated local recipe and the checked-out p4a
# recipe. The latter is the recipe that some p4a versions actually import.
RECIPE_DIR="$("$PY" - "$SPEC" <<'GET_RECIPE_DIR'
from configparser import ConfigParser
from pathlib import Path
import sys

spec = Path(sys.argv[1]).resolve()
config = ConfigParser(interpolation=None)
config.read(spec, encoding="utf-8")
value = config.get("buildozer", "recipe_dir", fallback="").strip()
if value:
    recipe_dir = Path(value).expanduser()
    if not recipe_dir.is_absolute():
        recipe_dir = spec.parent / recipe_dir
    print(recipe_dir.resolve())
GET_RECIPE_DIR
)"
[[ -n "$RECIPE_DIR" && -d "$RECIPE_DIR" ]] || {
  echo "Could not resolve the generated Buildozer [buildozer] recipe_dir from $SPEC" >&2
  exit 1
}
echo "Patching the active python-for-android recipe directory: $RECIPE_DIR"
P4A_RECIPES="$APP_DIR/.buildozer/android/platform/python-for-android/pythonforandroid/recipes"
"$PY" - "$RECIPE_DIR" "$P4A_RECIPES" <<'PATCH_RECIPE'
from pathlib import Path
import re
import sys

roots = [Path(arg) for arg in sys.argv[1:]]
pattern = re.compile(
    r'''(?m)^(?P<indent>[ \t]*)shutil\.copyfile\(\s*
        lib_dir\.parent\.parent\s*/\s*f?["']QtQuickLayouts\.abi3\.so["']\s*,
        \s*Path\(self\.ctx\.get_libs_dir\(arch\.arch\)\)\s*/\s*f?["']QtQuickLayouts\.abi3\.so["']
        \s*\)''',
    re.VERBOSE,
)
replacement = (
    "{indent}quick_layouts_binding = lib_dir.parent.parent / 'QtQuickLayouts.abi3.so'\n"
    "{indent}if quick_layouts_binding.is_file():\n"
    "{indent}    shutil.copyfile(\n"
    "{indent}        quick_layouts_binding,\n"
    "{indent}        Path(self.ctx.get_libs_dir(arch.arch)) / quick_layouts_binding.name,\n"
    "{indent}    )\n"
    "{indent}else:\n"
    "{indent}    info('Skipping optional QtQuickLayouts Python binding; Qt runtime libraries were copied from the wheel')"
)

patched = []
already_patched = []
searched = []
for root in roots:
    if not root.is_dir():
        continue
    for recipe in root.rglob("__init__.py"):
        try:
            source = recipe.read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            continue
        if "QtQuickLayouts.abi3.so" not in source:
            continue
        searched.append(str(recipe))
        # Do not trust a marker comment/variable alone: a cached or locally
        # modified recipe can contain both a guard and an older unconditional
        # copy. Always remove the unconditional copy wherever it occurs.
        updated, count = pattern.subn(
            lambda match: replacement.format(indent=match.group("indent")),
            source,
        )
        if count:
            recipe.write_text(updated, encoding="utf-8")
            source = updated
            patched.append(str(recipe))

        # Buildozer/p4a caches recipe bytecode between runs. Remove it so the
        # interpreter cannot execute an older compiled version of this recipe.
        has_guard = "quick_layouts_binding.is_file()" in source
        has_unconditional = bool(re.search(
            r"(?s)shutil\.copyfile\(\s*lib_dir\.parent\.parent\s*/\s*f?['\"]QtQuickLayouts\.abi3\.so['\"]",
            source,
        ))
        if has_guard and not has_unconditional:
            already_patched.append(str(recipe))
            for cache_dir in recipe.parent.rglob("__pycache__"):
                import shutil
                shutil.rmtree(cache_dir, ignore_errors=True)
        else:
            raise SystemExit(
                f"QtQuickLayouts recipe is not safely guarded: {recipe}; "
                f"patched={count}, guard={has_guard}, unconditional={has_unconditional}"
            )

if not patched and not already_patched:
    raise SystemExit(
        "Could not patch the QtQuickLayouts recipe. Searched roots: "
        + ", ".join(str(root) for root in roots)
        + "; matching recipes found: "
        + (", ".join(searched) or "none")
        + ". Refusing to continue with the known unconditional copy."
    )

for recipe in patched:
    print(f"Patched optional QtQuickLayouts binding copy: {recipe}")
for recipe in already_patched:
    print(f"QtQuickLayouts binding copy already guarded: {recipe}")
PATCH_RECIPE

exec "$REAL_BUILDOZER" "$@"
WRAPPER
chmod +x "$WRAPPER_DIR/buildozer"
export JARVIS_REAL_BUILDOZER="$(command -v buildozer || true)"
export PATH="$WRAPPER_DIR:$HOME/.local/bin:$PATH"

if grep -Eiq '(^|[[:space:]])(from[[:space:]]+brain[[:space:]]+import|import[[:space:]]+(sounddevice|faster_whisper|piper))' "$APP_DIR/main.py" "$APP_DIR/android_backend.py"; then
  fail "Desktop-only audio/Brain dependency found in the Android entry point or backend."
fi

cd "$APP_DIR"

# pyside6-android-deploy invokes Buildozer as "python -m buildozer", which
# bypasses the executable wrapper above. Therefore patch and invalidate the
# recipe cache here, before the deploy tool imports python-for-android recipes.
"$PY" - "$APP_DIR/deployment/recipes" "$APP_DIR/.buildozer/android/platform/python-for-android/pythonforandroid/recipes" <<'PATCH_ACTIVE_RECIPES'
from pathlib import Path
import re
import shutil
import sys

roots = [Path(arg) for arg in sys.argv[1:]]
copy_pattern = re.compile(
    r'''(?m)^(?P<indent>[ \t]*)shutil\.copyfile\(\s*
        lib_dir\.parent\.parent\s*/\s*f?["']QtQuickLayouts\.abi3\.so["']\s*,
        \s*Path\(self\.ctx\.get_libs_dir\(arch\.arch\)\)\s*/\s*f?["']QtQuickLayouts\.abi3\.so["']
        \s*\)''',
    re.VERBOSE,
)
replacement = (
    "{indent}quick_layouts_binding = lib_dir.parent.parent / 'QtQuickLayouts.abi3.so'\n"
    "{indent}if quick_layouts_binding.is_file():\n"
    "{indent}    shutil.copyfile(\n"
    "{indent}        quick_layouts_binding,\n"
    "{indent}        Path(self.ctx.get_libs_dir(arch.arch)) / quick_layouts_binding.name,\n"
    "{indent}    )\n"
    "{indent}else:\n"
    "{indent}    info('Skipping optional QtQuickLayouts Python binding; Qt runtime libraries were copied from the wheel')"
)
found = 0
for root in roots:
    if not root.is_dir():
        continue
    for recipe in root.rglob("__init__.py"):
        try:
            source = recipe.read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            continue
        if "QtQuickLayouts.abi3.so" not in source:
            continue
        source, count = copy_pattern.subn(
            lambda match: replacement.format(indent=match.group("indent")),
            source,
        )
        if "quick_layouts_binding.is_file()" not in source or re.search(
            r"shutil\.copyfile\(\s*lib_dir\.parent\.parent\s*/\s*f?['\"]QtQuickLayouts\.abi3\.so['\"]",
            source,
        ):
            raise SystemExit(f"Unsafe QtQuickLayouts recipe remains: {recipe}")
        # Always rewrite the source and clear bytecode so stale same-size/same-
        # timestamp pyc files cannot restore the old unconditional copy.
        recipe.write_text(source, encoding="utf-8")
        for cache_dir in recipe.parent.rglob("__pycache__"):
            shutil.rmtree(cache_dir, ignore_errors=True)
        print(f"Verified active QtQuickLayouts recipe (replacements={count}): {recipe}")
        found += 1
if not found:
    raise SystemExit("No QtQuickLayouts recipe found before Android deploy; refusing to build.")
PATCH_ACTIVE_RECIPES

"$PY" -m py_compile main.py android_backend.py
"$DEPLOY" --config-file "$APP_DIR/pysidedeploy.spec" \
  --name Jarvis \
  --wheel-pyside="$PYSIDE_WHEEL" \
  --wheel-shiboken="$SHIBOKEN_WHEEL" \
  --extra-modules=QuickControls2,QuickLayouts,Network \
  --force \
  --keep-deployment-files \
  --verbose

APK="$(find "$APP_DIR" -type f -name '*.apk' -printf '%T@ %p\n' 2>/dev/null | sort -nr | head -1 | cut -d' ' -f2-)"
if [[ -z "$APK" ]]; then
  APK="$(find "$PROJECT" -maxdepth 6 -type f -name '*.apk' -printf '%T@ %p\n' 2>/dev/null | sort -nr | head -1 | cut -d' ' -f2-)"
fi
[[ -n "$APK" && -f "$APK" ]] || fail "pyside6-android-deploy completed without an APK. See the deployment log above."

OUT_DIR="$PROJECT/dist/android"
mkdir -p "$OUT_DIR"
OUT="$OUT_DIR/Jarvis-Android-arm64-debug.apk"
cp -f "$APK" "$OUT"
unzip -t "$OUT" >/dev/null || fail "APK ZIP integrity check failed."
echo
echo "[OK] APK ready: $OUT"
sha256sum "$OUT"
if command -v adb >/dev/null 2>&1; then
  echo "Install on a connected device with: adb install -r '$OUT'"
fi
