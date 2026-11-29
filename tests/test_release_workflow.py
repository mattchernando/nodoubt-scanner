"""The release workflow is present and matches the checksum contract."""

from pathlib import Path


def test_release_workflow_is_tag_only_and_checks_main():
    text = Path(".github/workflows/release.yml").read_text(encoding="utf-8")
    assert 'tags:' in text
    assert '"v*.*.*"' in text
    assert "origin/main" in text
    assert "NoDoubtScanner-win64.zip" in text
    assert "sha256" in text.lower()
    # GNU text form: lowercase hex, two spaces, the file name.
    assert 'ToLowerInvariant()' in text
    assert '"$hash  $name`n"' in text
    assert "pull_request" not in text
