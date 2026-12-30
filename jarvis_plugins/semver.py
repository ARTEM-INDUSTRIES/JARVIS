"""Strict SemVer 2.0 parsing, precedence and version-range matching.

Pure Python, stdlib only. Shared by plugin dependency resolution and runtime
version compatibility checks. Never executes external code.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from functools import total_ordering
from typing import Any

_SEMVER_CORE_RE = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$")
_PRERELEASE_RE = re.compile(r"^[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*$")
_BUILD_RE = re.compile(r"^[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*$")

# Comparator token inside a range constraint. Partial versions (1, 1.2) and
# wildcards (1.x, *, x) are allowed on the right-hand side.
_TOKEN_RE = re.compile(
    r"^(?P<op>>=|<=|==|=|>|<|\^|~>|~)?\s*[vV]?"
    r"(?P<major>0|[1-9]\d*|[xX*])"
    r"(?:\.(?P<minor>0|[1-9]\d*|[xX*]))?"
    r"(?:\.(?P<patch>0|[1-9]\d*|[xX*]))?"
    r"(?:-(?P<pre>[0-9A-Za-z.-]+))?"
    r"(?:\+(?P<build>[0-9A-Za-z.-]+))?$"
)


def _parse_prerelease(raw: str | None) -> tuple[str, ...] | None:
    if not raw:
        return ()
    if not _PRERELEASE_RE.fullmatch(raw):
        return None
    parts = tuple(raw.split("."))
    for p in parts:
        # SemVer 2.0: numeric identifiers MUST NOT include leading zeroes.
        if p.isdigit() and len(p) > 1 and p.startswith("0"):
            return None
    return parts


def _compare_prerelease(a: tuple[str, ...], b: tuple[str, ...]) -> int:
    if not a and not b:
        return 0
    if not a:
        return 1  # release > prerelease
    if not b:
        return -1
    for left, right in zip(a, b):
        if left == right:
            continue
        ln, rn = left.isdigit(), right.isdigit()
        if ln and rn:
            li, ri = int(left), int(right)
            return -1 if li < ri else 1
        if ln:
            return -1  # numeric identifiers < non-numeric identifiers
        if rn:
            return 1
        return -1 if left < right else 1
    if len(a) == len(b):
        return 0
    return -1 if len(a) < len(b) else 1


@total_ordering
@dataclass(frozen=True)
class SemVer:
    major: int
    minor: int
    patch: int
    prerelease: tuple[str, ...] = ()
    build: str = ""

    @classmethod
    def parse(cls, text: Any, *, allow_partial: bool = False) -> "SemVer | None":
        raw = str(text or "").strip()
        if raw.startswith(("v", "V", "=")):
            raw = raw[1:].strip()
        if not raw or len(raw) > 128:
            return None
        build = ""
        if "+" in raw:
            raw, build_s = raw.split("+", 1)
            if not _BUILD_RE.fullmatch(build_s):
                return None
            build = build_s
        pre: tuple[str, ...] = ()
        if "-" in raw:
            raw, pre_s = raw.split("-", 1)
            parsed_pre = _parse_prerelease(pre_s)
            if parsed_pre is None:
                return None
            pre = parsed_pre
        parts = raw.split(".")
        if not allow_partial and len(parts) != 3:
            return None
        if not (1 <= len(parts) <= 3):
            return None
        nums: list[int] = []
        for p in parts:
            if not re.fullmatch(r"(0|[1-9]\d*)", p):
                return None
            nums.append(int(p))
        while len(nums) < 3:
            nums.append(0)
        return cls(nums[0], nums[1], nums[2], pre, build)

    @property
    def base(self) -> tuple[int, int, int]:
        return (self.major, self.minor, self.patch)

    def compare(self, other: "SemVer") -> int:
        if self.base != other.base:
            return -1 if self.base < other.base else 1
        return _compare_prerelease(self.prerelease, other.prerelease)

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, SemVer):
            return NotImplemented
        # Build metadata is ignored for version precedence (SemVer 2.0 §10).
        return self.compare(other) == 0

    def __hash__(self) -> int:
        return hash((self.major, self.minor, self.patch, self.prerelease))

    def __lt__(self, other: SemVer) -> bool:
        return self.compare(other) < 0

    def __str__(self) -> str:
        s = f"{self.major}.{self.minor}.{self.patch}"
        if self.prerelease:
            s += "-" + ".".join(self.prerelease)
        if self.build:
            s += "+" + self.build
        return s


def parse_semver(text: Any) -> SemVer | None:
    """Strict X.Y.Z semver parse (optional leading v/V/=)."""
    return SemVer.parse(text, allow_partial=False)


def is_wildcard_part(part: str | None) -> bool:
    return part is None or part in ("x", "X", "*")


def _next_boundary(major: int, minor: int | None) -> SemVer:
    if minor is None:
        return SemVer(major + 1, 0, 0)
    return SemVer(major, minor + 1, 0)


def _match_comparator(pv: SemVer, op: str, m: re.Match[str]) -> tuple[bool, tuple[int, int, int] | None]:
    """Return (satisfied, prerelease_anchor_base_or_None)."""
    major_s, minor_s, patch_s = m.group("major"), m.group("minor"), m.group("patch")
    pre_raw, build_raw = m.group("pre"), m.group("build")
    pre = _parse_prerelease(pre_raw)
    if pre is None or (build_raw is not None and not _BUILD_RE.fullmatch(build_raw)):
        return False, None

    anchor = None
    if pre and not is_wildcard_part(major_s) and not is_wildcard_part(minor_s) and not is_wildcard_part(patch_s):
        anchor = (int(major_s), int(minor_s), int(patch_s))

    if is_wildcard_part(major_s):
        # '*', 'x', 'X': >=/= match everything, >/< match nothing.
        ok = op in ("", "=", "==", ">=", "<=", "^", "~", "~>")
        return ok, None

    maj = int(major_s)
    minor = None if is_wildcard_part(minor_s) else int(minor_s)
    patch = None if is_wildcard_part(patch_s) else int(patch_s)
    partial = minor is None or patch is None
    base = SemVer(maj, minor or 0, patch or 0, pre if not partial else (), build_raw or "")

    if op in ("", "=", "=="):
        if minor is None:
            return pv.major == maj, anchor
        if patch is None:
            return (pv.major, pv.minor) == (maj, minor), anchor
        return pv.compare(base) == 0, anchor

    if op == "^":
        if pv.compare(base) < 0:
            return False, anchor
        if maj > 0:
            upper = SemVer(maj + 1, 0, 0)
        elif minor is None:
            upper = SemVer(1, 0, 0)
        elif minor > 0 or patch is None:
            upper = SemVer(0, minor + 1, 0)
        else:
            upper = SemVer(0, 0, (patch or 0) + 1)
        return pv.compare(upper) < 0, anchor

    if op in ("~", "~>"):
        if pv.compare(base) < 0:
            return False, anchor
        upper = _next_boundary(maj, minor)
        return pv.compare(upper) < 0, anchor

    if op == ">=":
        return pv.compare(base) >= 0, anchor
    if op == ">":
        bound = _next_boundary(maj, minor) if partial else base
        return pv.compare(bound) >= 0, anchor
    if op == "<=":
        if partial:
            return pv.compare(_next_boundary(maj, minor)) < 0, anchor
        return pv.compare(base) <= 0, anchor
    if op == "<":
        return pv.compare(base) < 0, anchor
    return False, None


def _match_branch(pv: SemVer, branch: str) -> bool:
    branch = branch.strip()
    if not branch or branch in ("*", "x", "X"):
        return True
    # Normalize spaces between operator and version: ">= 1.0 < 2.0" -> ">=1.0 <2.0".
    branch = re.sub(r"(>=|<=|==|=|>|<|\^|~>)\s+(?=\S)", r"\1", branch)
    # Hyphen range: "1.0.0 - 2.0.0" (only a single ' - ' separator).
    hm = re.fullmatch(r"(\S+)\s+-\s+(\S+)", branch)
    if hm:
        branch = f">={hm.group(1)} <={hm.group(2)}"
    tokens = [t for t in re.split(r"[\s,]+", branch) if t]
    if not tokens:
        return True

    saw_prerelease_anchor = False
    for token in tokens:
        m = _TOKEN_RE.fullmatch(token)
        if not m:
            return False
        ok, anchor = _match_comparator(pv, m.group("op") or "", m)
        if not ok:
            return False
        if anchor is not None and anchor == pv.base:
            saw_prerelease_anchor = True

    # node-semver rule: a prerelease version satisfies a range only if a comparator
    # on the same [major, minor, patch] tuple explicitly mentions a prerelease.
    if pv.prerelease and not saw_prerelease_anchor:
        return False
    return True


def _is_simple_ref_constraint(constraint: str) -> bool:
    return not any(ch in constraint for ch in (" ", ",", "<", ">", "=", "^", "~", "*", "|")) and constraint not in ("x", "X")


def version_matches(version: str, constraint: str) -> bool:
    """Check `version` (plugin/tag version) against a SemVer range or exact tag ref.

    Supported: '', '*', 'latest', '1.2.3', 'v1.2.3', '=1.2.3', '>=', '<=', '>', '<',
    '^' (with correct 0.x semantics), '~'/'~>', partial versions ('1.2', '1'),
    wildcards ('1.2.x', '1.x'), compound ranges ('>=1.0.0 <2.0.0', comma separated),
    hyphen ranges ('1.0.0 - 2.0.0'), '||' alternatives and prerelease tags.
    Non-semver strings (branch/tag names like 'main') match by exact name.
    """
    c = str(constraint or "").strip()
    v_raw = str(version or "").strip()
    if c in ("", "*", "latest"):
        return True
    pv = SemVer.parse(v_raw, allow_partial=False)
    if pv is None:
        # Non-semver tag/branch names: exact match (allow leading 'v' difference),
        # also support '||' alternatives of plain refs.
        branches = [b.strip() for b in c.split("||") if b.strip()]
        for b in branches:
            if _is_simple_ref_constraint(b) and (
                b == v_raw or b.lstrip("vV") == v_raw.lstrip("vV")
            ):
                return True
        return False
    branches = c.split("||")
    for branch in branches:
        if _match_branch(pv, branch):
            return True
    return False


def is_semver_constraint(constraint: str) -> bool:
    """True if `constraint` denotes a SemVer range/version (vs branch/sha name)."""
    c = str(constraint or "").strip()
    if c in ("", "*", "latest", "x", "X"):
        return True
    if "||" in c or " - " in c or "," in c:
        return True
    normalized = re.sub(r"(>=|<=|==|=|>|<|\^|~>)\s+(?=\S)", r"\1", c)
    tokens = [t for t in re.split(r"[\s,]+", normalized) if t]
    for tok in tokens:
        if not _TOKEN_RE.fullmatch(tok):
            return False
    return bool(tokens)


def runtime_requirement_satisfied(
    version: str,
    requirement: str,
    *,
    bare_means_min: bool = False,
) -> tuple[bool, str]:
    """Check detected interpreter `version` against manifest runtime `requirement`.

    - bare_means_min=True (Lua contract): '5.4' / '>=5.4' mean >= 5.4.0.
    - bare_means_min=False (Python/Node/Ruby): bare major '3'/'20' means major series
      (major == 3 / 20); 'X.Y' means >= X.Y.0 within same major; explicit range
      operators use version_matches().
    """
    req = str(requirement or "").strip()
    pv = SemVer.parse(version, allow_partial=False) or SemVer.parse(version, allow_partial=True)
    if pv is None:
        return False, f"Не удалось определить версию интерпретатора: {version!r}"
    if req in ("", "*"):
        return True, str(pv)
    norm = req[1:].strip() if req.startswith(("v", "V")) else req
    if bare_means_min:
        m = re.fullmatch(r"(>=\s*)?(\d+)(?:\.(\d+))?(?:\.(\d+))?", norm)
        if m:
            target = SemVer(int(m.group(2)), int(m.group(3) or 0), int(m.group(4) or 0))
            ok = pv.compare(target) >= 0
            label = f"{target}" if m.group(1) else f"{target} (минимум)"
            return ok, (f"{pv} соответствует '{label}'" if ok else f"Требуется версия >= {target}, найдена {pv}")
    ok = version_matches(str(pv), req)
    return ok, (f"{pv} соответствует '{req}'" if ok else f"Версия {pv} не удовлетворяет требованию '{req}'")
