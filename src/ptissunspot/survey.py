"""Measure one image per day over a range of dates."""

import logging
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, time, timedelta
from pathlib import Path

from ptissunspot.detection import SunspotGroup, find_groups
from ptissunspot.jsoc import NoImageError, closest_record, load_image

# Each worker holds about 1 GB while it measures an image.
WORKERS = 2

log = logging.getLogger(__name__)


def measure_days(
    first: date, last: date, cache_dir: Path
) -> Iterator[tuple[datetime, list[SunspotGroup]]]:
    """The groups seen nearest 00:00 TAI on each date, in date order.

    Dates without a usable image are logged and skipped. HMI loses some to
    eclipses and calibration.
    """

    def measure(day: date) -> tuple[datetime, list[SunspotGroup]] | None:
        try:
            record = closest_record(datetime.combine(day, time()))
        except NoImageError as error:
            log.warning("skipping %s: %s", day, error)
            return None
        return record.observed, find_groups(
            load_image(record, cache_dir), record.geometry
        )

    days = [first + timedelta(days=n) for n in range((last - first).days + 1)]
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        for frame in pool.map(measure, days):
            if frame is not None:
                yield frame
