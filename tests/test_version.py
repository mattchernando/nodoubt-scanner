"""Semver precedence, including pre-release and dev builds."""

import pytest

from nodoubt_scanner.version import (
    MILESTONE_1,
    about_text,
    current_version,
    is_newer,
    parse_version,
    resolve_build_version,
    resolve_build_version_from_environ,
    write_version_source,
)


def test_current_version_is_dev_until_a_release_build():
    assert current_version() == "0.0.0-dev"
    assert MILESTONE_1 == "0.1.0"


def test_milestone_1_is_newer_than_a_dev_build():
    assert is_newer("0.1.0", "0.0.0-dev")
    assert not is_newer("0.0.0-dev", "0.1.0")
    assert not is_newer("0.1.0", "0.1.0")
    assert is_newer("0.1.1", "0.1.0")


def test_semver_precedence_examples():
    order = [
        "1.0.0-alpha",
        "1.0.0-alpha.1",
        "1.0.0-alpha.beta",
        "1.0.0-beta",
        "1.0.0-beta.2",
        "1.0.0-beta.11",
        "1.0.0-rc.1",
        "1.0.0",
    ]
    parsed = [parse_version(item) for item in order]
    assert parsed == sorted(parsed)
    assert all(left < right for left, right in zip(parsed, parsed[1:]))


def test_build_metadata_does_not_affect_order():
    assert parse_version("1.0.0+build.1") == parse_version("1.0.0+build.2")
    assert parse_version("1.0.0+build.1") == parse_version("1.0.0")
    assert not is_newer("1.0.0+g1", "1.0.0")


def test_leading_v_is_accepted():
    assert parse_version("v0.1.0") == parse_version("0.1.0")
    assert str(parse_version("V1.2.3-rc.1")) == "1.2.3-rc.1"


@pytest.mark.parametrize(
    "text",
    ["", "1.0", "1.0.0-", "01.0.0", "1.0.0-01", "nope", "1.0.0-rc..1"],
)
def test_invalid_versions_are_rejected(text):
    with pytest.raises(ValueError):
        parse_version(text)


def test_write_version_source_is_a_literal(tmp_path):
    path = tmp_path / "_version.py"
    with pytest.raises(ValueError):
        write_version_source(path, '0.1.0"; import os')
    write_version_source(path, "v0.1.1-rc.1")
    text = path.read_text(encoding="utf-8")
    assert '__version__ = "0.1.1-rc.1"\n' in text
    assert "import os" not in text


SHA = "f84cacf207eb2cfb5496e380e7b2f2e396385329"


def test_pull_request_ref_stays_a_dev_build():
    version = resolve_build_version(
        ref_type="branch",
        ref_name="5/merge",
        sha=SHA,
    )
    assert version == "0.0.0-dev+f84cacf207eb"
    assert parse_version(version) == parse_version("0.0.0-dev")
    assert parse_version(version) < parse_version("0.1.0")


def test_branch_named_like_a_tag_is_still_dev():
    version = resolve_build_version(ref_type="branch", ref_name="v0.1.0", sha="abcdef1234567890")
    assert version == "0.0.0-dev+abcdef123456"


def test_tag_ref_stamps_the_release_version():
    assert resolve_build_version(ref_type="tag", ref_name="v0.1.1", sha=SHA) == "0.1.1"
    assert (
        resolve_build_version(ref_type="tag", ref_name="refs/tags/v1.2.3-rc.1")
        == "1.2.3-rc.1"
    )


def test_a_tag_that_is_not_semver_is_rejected():
    with pytest.raises(ValueError, match="not a semantic version"):
        resolve_build_version(ref_type="tag", ref_name="5/merge", sha=SHA)
    with pytest.raises(ValueError, match="not a semantic version"):
        resolve_build_version(ref_type="tag", ref_name="v5/merge")


def test_environ_pull_request_uses_the_short_sha():
    version = resolve_build_version_from_environ(
        {
            "GITHUB_REF_TYPE": "branch",
            "GITHUB_REF_NAME": "5/merge",
            "GITHUB_SHA": SHA,
            "NODOUBT_VERSION": "",
        }
    )
    assert version == "0.0.0-dev+f84cacf207eb"


def test_explicit_version_overrides_the_ref():
    assert (
        resolve_build_version_from_environ(
            {
                "NODOUBT_VERSION": "v1.4.0",
                "GITHUB_REF_TYPE": "branch",
                "GITHUB_REF_NAME": "5/merge",
                "GITHUB_SHA": SHA,
            }
        )
        == "1.4.0"
    )


def test_bad_explicit_version_is_rejected():
    with pytest.raises(ValueError, match="not a semantic version"):
        resolve_build_version(explicit="5/merge", ref_type="tag", ref_name="v0.1.0")


def test_local_build_without_a_sha_is_plain_dev():
    assert resolve_build_version() == "0.0.0-dev"


def test_stamped_source_keeps_build_metadata(tmp_path):
    path = tmp_path / "_version.py"
    write_version_source(path, "0.0.0-dev+f84cacf207eb")
    text = path.read_text(encoding="utf-8")
    assert '__version__ = "0.0.0-dev+f84cacf207eb"\n' in text


def test_about_text_names_the_version_and_milestone_1():
    text = about_text("0.0.0-dev")
    assert "0.0.0-dev" in text
    assert "0.1.0" in text
    assert "Programs" in text
    assert text.endswith("Powered by HernandoMediaLLC")
