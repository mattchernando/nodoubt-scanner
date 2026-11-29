"""Every GitHub Action is pinned to a full commit SHA."""

import re
from pathlib import Path

_USES = re.compile(r"uses:\s+\S+@([0-9a-f]{40})\s+#\s+v\d")


def test_workflow_uses_are_full_commit_shas():
    workflows = sorted(Path(".github/workflows").glob("*.yml"))
    assert workflows
    for path in workflows:
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            if "uses:" not in line:
                continue
            assert _USES.search(line), f"{path}:{number} is not a 40-character SHA: {line.strip()}"


def test_test_workflow_is_read_only():
    text = Path(".github/workflows/test.yml").read_text(encoding="utf-8")
    assert "permissions:" in text
    assert "contents: read" in text
    assert "contents: write" not in text


def test_release_workflow_writes_only_on_the_release_job():
    text = Path(".github/workflows/release.yml").read_text(encoding="utf-8")
    assert "environment: release" in text
    assert "MINISIGN_SECRET_KEY" in text
    assert "MINISIGN_SECRET_KEY_PASSWORD" in text
    assert ".minisig" in text
    assert "--clobber" not in text
    assert "37b600344e20c19314b2e82813db2bfdcc408b77b876f7727889dbd46d539479" in text
    assert r"minisign-win64\x86_64\minisign.exe" in text
    assert "contents: write" in text
    assert text.count("contents: write") == 1
