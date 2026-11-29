"""The copied CSVs must stay byte-for-byte, including CRLF and no BOM."""

from tests.conftest import FIXTURES, assert_crlf_no_bom

FIXTURE_NAMES = (
    "staged_import_20261026_tla.csv",
    "manabox_20261026_tla.csv",
    "locations.csv",
)


def test_csv_fixtures_are_crlf_without_bom():
    for name in FIXTURE_NAMES:
        data = (FIXTURES / name).read_bytes()
        assert_crlf_no_bom(data)
        assert data.count(b"\r\n") >= 2
