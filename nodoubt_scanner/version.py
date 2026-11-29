"""Semantic versions for update checks and the About dialog.

Comparison follows SemVer 2.0.0. A leading ``v`` is accepted so a git tag can
be compared directly. Build metadata (``+...``) does not affect precedence.
``0.1.0`` is Milestone 1.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from functools import total_ordering
from pathlib import Path

from nodoubt_scanner._version import __version__

MILESTONE_1 = "0.1.0"
POWERED_BY = "Powered by HernandoMediaLLC"

_CORE = r"0|[1-9]\d*"
_IDENT = r"(?:0|[1-9]\d*|[0-9A-Za-z-]*[A-Za-z-][0-9A-Za-z-]*)"
_SEMVER = re.compile(
    rf"^({_CORE})\.({_CORE})\.({_CORE})"
    rf"(?:-({_IDENT}(?:\.{_IDENT})*))?"
    rf"(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?$"
)


def current_version() -> str:
    """Version baked into this build."""
    return __version__


@total_ordering
@dataclass(frozen=True)
class Version:
    major: int
    minor: int
    patch: int
    prerelease: tuple[str, ...] = ()

    def _key(self) -> tuple:
        # A release sorts above every pre-release with the same core numbers.
        release_rank = 0 if self.prerelease else 1
        return (
            self.major,
            self.minor,
            self.patch,
            release_rank,
            tuple(_identifier_key(part) for part in self.prerelease),
        )

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Version):
            return NotImplemented
        return self._key() == other._key()

    def __lt__(self, other: object) -> bool:
        if not isinstance(other, Version):
            return NotImplemented
        return self._key() < other._key()

    def __str__(self) -> str:
        text = f"{self.major}.{self.minor}.{self.patch}"
        if self.prerelease:
            text += "-" + ".".join(self.prerelease)
        return text


def _identifier_key(part: str) -> tuple:
    # Numeric identifiers have lower precedence than non-numeric ones.
    if part.isdigit():
        return (0, int(part))
    return (1, part)


def parse_version(value: str) -> Version:
    """Parse a semver string. A single leading ``v`` is ignored."""
    text = value.strip()
    if text[:1] in {"v", "V"}:
        text = text[1:]
    match = _SEMVER.fullmatch(text)
    if match is None:
        raise ValueError(f"Not a semantic version: {value!r}")
    major, minor, patch, pre = match.groups()
    parts = tuple(pre.split(".")) if pre else ()
    return Version(int(major), int(minor), int(patch), parts)


def is_newer(latest: str, current: str) -> bool:
    return parse_version(latest) > parse_version(current)


def canonical_version(value: str) -> str:
    """Return ``value`` as semver with one leading ``v`` removed.

    Build metadata is kept. ``parse_version`` checks the shape, then the
    original build suffix is appended again because comparison ignores it.
    """
    parsed = parse_version(value)
    text = value.strip()
    if text[:1] in {"v", "V"}:
        text = text[1:]
    rendered = str(parsed)
    if "+" in text:
        rendered += "+" + text.split("+", 1)[1]
    return rendered


def resolve_build_version(
    *,
    explicit: str | None = None,
    ref_type: str | None = None,
    ref_name: str | None = None,
    sha: str | None = None,
) -> str:
    """Choose the version stamped into a build.

    ``NODOUBT_VERSION`` (``explicit``) wins when it is set. A GitHub tag is
    used only when ``ref_type`` is ``tag`` and ``ref_name`` is ``v`` plus
    semver; any other tag is an error. Pull requests, branches, and local
    builds become ``0.0.0-dev``, with ``+<short sha>`` when a commit id is
    available. Build metadata does not change update precedence, so a dev
    build stays older than 0.1.0.
    """
    if explicit is not None and explicit.strip():
        try:
            return canonical_version(explicit)
        except ValueError as exc:
            raise ValueError(f"Version {explicit!r} is not a semantic version.") from exc
    if (ref_type or "").strip().lower() == "tag":
        return _version_from_tag(ref_name or "")
    return _dev_version(sha)


def resolve_build_version_from_environ(environ: dict[str, str] | None = None) -> str:
    """Resolve a build version from process env, or from ``environ`` in tests."""
    env = os.environ if environ is None else environ
    return resolve_build_version(
        explicit=_blank_to_none(env.get("NODOUBT_VERSION")),
        ref_type=_blank_to_none(env.get("GITHUB_REF_TYPE")),
        ref_name=_blank_to_none(env.get("GITHUB_REF_NAME")),
        sha=_blank_to_none(env.get("GITHUB_SHA")),
    )


def _version_from_tag(ref_name: str) -> str:
    text = ref_name.strip()
    if text.startswith("refs/tags/"):
        text = text[len("refs/tags/") :]
    if text[:1] not in {"v", "V"}:
        raise ValueError(f"Version {ref_name!r} is not a semantic version.")
    try:
        return canonical_version(text)
    except ValueError as exc:
        raise ValueError(f"Version {ref_name!r} is not a semantic version.") from exc


def _dev_version(sha: str | None) -> str:
    short = _short_sha(sha)
    if short:
        return f"0.0.0-dev+{short}"
    return "0.0.0-dev"


def _short_sha(sha: str | None) -> str | None:
    if not sha:
        return None
    text = sha.strip().lower()
    if re.fullmatch(r"[0-9a-f]{7,64}", text) is None:
        return None
    return text[:12]


def _blank_to_none(value: str | None) -> str | None:
    if value is None:
        return None
    text = value.strip()
    return text or None


def write_version_source(path: Path, version: str) -> None:
    """Overwrite ``_version.py``. ``version`` must already be valid semver."""
    literal = canonical_version(version)
    path.write_text(
        '"""Build-stamped version.\n'
        "\n"
        "Source checkouts and local builds keep ``0.0.0-dev``. A release build\n"
        "overwrites this file from the ``vX.Y.Z`` tag and restores it afterward.\n"
        '"""\n'
        "\n"
        f'__version__ = "{literal}"\n',
        encoding="utf-8",
        newline="\n",
    )


def about_text(version: str | None = None) -> str:
    from nodoubt_scanner.paths import install_dir_hint

    current = version if version is not None else current_version()
    return (
        f"NoDoubt Scanner {current}\n\n"
        f"Milestone 1 is version {MILESTONE_1}.\n"
        f"The installed app lives in {install_dir_hint()}.\n\n"
        f"{POWERED_BY}"
    )
