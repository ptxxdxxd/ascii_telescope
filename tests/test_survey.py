from datetime import date, datetime
from pathlib import Path

import pytest

from ptissunspot import survey
from ptissunspot.download import DownloadError
from ptissunspot.jsoc import ContinuumRecord
from ptissunspot.survey import measure_days


def test_failed_download_stops_the_run(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    asked_for: list[datetime] = []

    def unreachable(when: datetime) -> ContinuumRecord:
        asked_for.append(when)
        raise DownloadError("http://jsoc.stanford.edu: HTTP 503")

    monkeypatch.setattr(survey, "closest_record", unreachable)

    with pytest.raises(DownloadError):
        list(measure_days(date(2026, 1, 1), date(2026, 6, 30), tmp_path))

    # The rest of the half year must not be requested first.
    assert len(asked_for) < 180
