# astropy publishes no type stubs.
# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false

from datetime import datetime
from pathlib import Path

import numpy as np
import pytest
from astropy.io import fits
from numpy.typing import NDArray

from ptissunspot import jsoc
from ptissunspot.jsoc import JsocError, closest_record, load_image

RECORDED = Path(__file__).parent / "data"


class RecordedJsoc:
    """Serves saved JSOC replies and counts the requests made."""

    def __init__(self, *replies: bytes) -> None:
        self.replies = list(replies)
        self.urls: list[str] = []

    def fetch(self, url: str) -> bytes:
        self.urls.append(url)
        return self.replies.pop(0)


def serve(monkeypatch: pytest.MonkeyPatch, *replies: bytes) -> RecordedJsoc:
    server = RecordedJsoc(*replies)
    monkeypatch.setattr(jsoc, "fetch", server.fetch)
    return server


def compressed_image(pixels: NDArray[np.int16], path: Path) -> bytes:
    fits.CompImageHDU(pixels, compression_type="RICE_1").writeto(path)
    return path.read_bytes()


def test_closest_record_carries_its_time_file_and_geometry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    serve(monkeypatch, (RECORDED / "jsoc_five_records.json").read_bytes())

    record = closest_record(datetime(2026, 12, 11, 0, 4))

    assert record.observed == datetime(2026, 12, 11)
    assert record.segment_path == "/SUM86/D2068889262/S00003/continuum.fits"
    assert record.geometry.crota2_deg == 180.013504
    assert record.geometry.crlt_obs_deg == -0.361955


def test_no_usable_image_near_the_date_is_reported(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    serve(monkeypatch, (RECORDED / "jsoc_no_records.json").read_bytes())
    with pytest.raises(JsocError, match="no usable HMI image within 3 hours of 2027"):
        closest_record(datetime(2027, 12, 11))


def test_jsoc_error_message_is_passed_on(monkeypatch: pytest.MonkeyPatch) -> None:
    serve(monkeypatch, (RECORDED / "jsoc_unknown_series.json").read_bytes())
    with pytest.raises(JsocError, match=r"nosuch\.series is not a valid series"):
        closest_record(datetime(2026, 12, 11))


def test_maintenance_page_instead_of_json_is_reported(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    serve(monkeypatch, b"<html>JSOC is down for maintenance</html>")
    with pytest.raises(JsocError, match="JSOC did not answer with JSON"):
        closest_record(datetime(2026, 12, 11))


def test_missing_pointing_keyword_is_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    reply = (RECORDED / "jsoc_five_records.json").read_bytes()
    serve(monkeypatch, reply.replace(b"-0.361955", b"MISSING"))
    with pytest.raises(JsocError, match="unexpected reply from JSOC"):
        closest_record(datetime(2026, 12, 11))


def test_image_is_downloaded_once(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    pixels = np.arange(64 * 64, dtype=np.int16).reshape(64, 64)
    server = serve(
        monkeypatch,
        (RECORDED / "jsoc_five_records.json").read_bytes(),
        compressed_image(pixels, tmp_path / "source.fits"),
    )
    record = closest_record(datetime(2026, 12, 11))
    cache = tmp_path / "cache"

    first = load_image(record, cache)
    second = load_image(record, cache)

    np.testing.assert_array_equal(first, pixels)
    np.testing.assert_array_equal(second, pixels)
    assert server.urls[1:] == [
        "http://jsoc.stanford.edu/SUM86/D2068889262/S00003/continuum.fits"
    ]


def test_damaged_download_is_not_left_in_the_cache(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    serve(
        monkeypatch,
        (RECORDED / "jsoc_five_records.json").read_bytes(),
        b"<html>file is offline</html>",
    )
    record = closest_record(datetime(2026, 12, 11))
    with pytest.raises(JsocError, match=r"S00003/continuum\.fits is not a FITS image"):
        load_image(record, tmp_path)
    assert list(tmp_path.iterdir()) == []
