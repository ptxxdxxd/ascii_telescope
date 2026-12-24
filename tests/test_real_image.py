"""The whole measurement on a real HMI frame, scored against NOAA."""

from dataclasses import replace
from datetime import date, datetime
from pathlib import Path

import pytest

from ptissunspot import jsoc
from ptissunspot.detection import find_groups
from ptissunspot.jsoc import closest_record, load_image
from ptissunspot.noaa import parse_regions
from ptissunspot.validation import match_regions

ROOT = Path(__file__).parent
FRAME = ROOT / "data" / "hmi_20261211_000000_TAI_binned_8x8.fits"
RECORDS = ROOT / "data" / "jsoc_five_records.json"
REGIONS = ROOT.parent / "validation" / "noaa_regions_2026-12-24.json"


def test_groups_in_a_real_frame_match_noaa(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    replies = [RECORDS.read_bytes(), FRAME.read_bytes()]

    def recorded(_url: str) -> bytes:
        return replies.pop(0)

    monkeypatch.setattr(jsoc, "fetch", recorded)
    record = closest_record(datetime(2026, 12, 11))
    image = load_image(record, tmp_path)
    # The stored frame averages 8 x 8 pixels to keep the repository small.
    full = record.geometry
    binned = replace(
        full,
        crpix1=(full.crpix1 - 0.5) / 8 + 0.5,
        crpix2=(full.crpix2 - 0.5) / 8 + 0.5,
        cdelt_arcsec=full.cdelt_arcsec * 8,
    )

    groups = find_groups(image, binned)

    regions = parse_regions(REGIONS.read_bytes())
    listed = [region for region in regions if region.observed == date(2026, 12, 10)]
    day = match_regions(groups, listed)
    assert [match.region.number for match in day.matches] == [4587, 4588, 4590]
    assert all(match.separation_deg < 3 for match in day.matches)
    assert day.missed == []
    # NOAA numbered this one 4591 a day later, 14 degrees further west.
    (new_group,) = day.unlisted
    assert (round(new_group.latitude), round(new_group.longitude)) == (18, 19)
