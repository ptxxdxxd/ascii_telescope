"""Measure the Sun's rotation from sunspot groups followed across the disk."""

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime

import numpy as np

from ptissunspot.detection import SunspotGroup
from ptissunspot.errors import PtissunspotError

# The Carrington frame turns once in 25.38 days against the stars. A group's
# drift in Carrington longitude, added to this, is its sidereal rate, with no
# correction needed for the Earth's motion.
CARRINGTON_DEG_PER_DAY = 360 / 25.38

# The limit used by Jha et al. (2021), doi:10.1007/s11207-021-01767-8. Beyond
# it, small errors on the image become large errors in longitude.
MAX_LONGITUDE_DEG = 70.0

# Rates between the equator and 40 degrees differ from the Carrington rate by
# less than 1 degree a day, so a group stays close to where it was.
MATCH_LATITUDE_DEG = 3.0
MATCH_LONGITUDE_DEG = 4.0
MAX_GAP_DAYS = 3.0

# Young groups spread out for a few days, which moves their centre and makes
# short tracks unreliable.
MIN_TRACK_DAYS = 3.0


class TooFewTracksError(PtissunspotError):
    pass


@dataclass
class Track:
    """One group's position over time. Carrington longitudes don't wrap."""

    days: list[float] = field(default_factory=list[float])
    latitudes: list[float] = field(default_factory=list[float])
    longitudes: list[float] = field(default_factory=list[float])

    @property
    def latitude(self) -> float:
        return float(np.mean(self.latitudes))

    @property
    def sidereal_rate(self) -> float:
        """Degrees per day."""
        drift = np.polynomial.Polynomial.fit(self.days, self.longitudes, deg=1)
        return CARRINGTON_DEG_PER_DAY + float(drift.convert().coef[1])


@dataclass(frozen=True)
class RotationLaw:
    """rate(latitude) = equator_rate + latitude_term * sin(latitude)^2."""

    equator_rate: float
    equator_rate_error: float
    latitude_term: float
    latitude_term_error: float
    track_count: int


def track_groups(
    frames: Sequence[tuple[datetime, Sequence[SunspotGroup]]],
) -> list[Track]:
    """Follow groups through frames given in time order."""
    if not frames:
        return []
    start = frames[0][0]
    tracks: list[Track] = []
    for observed, groups in frames:
        day = (observed - start).total_seconds() / 86400
        open_tracks = [
            track for track in tracks if day - track.days[-1] <= MAX_GAP_DAYS
        ]
        for group in groups:
            if abs(group.longitude) > MAX_LONGITUDE_DEG:
                continue
            track = _closest_track(group, open_tracks)
            if track is None:
                track = Track(longitudes=[group.carrington_longitude])
                tracks.append(track)
            else:
                open_tracks.remove(track)
                track.longitudes.append(
                    track.longitudes[-1] + _longitude_step(track, group)
                )
            track.days.append(day)
            track.latitudes.append(group.latitude)
    return [
        track for track in tracks if track.days[-1] - track.days[0] >= MIN_TRACK_DAYS
    ]


def fit_rotation(tracks: Sequence[Track]) -> RotationLaw:
    """Least-squares rotation law, with one-sigma errors from the scatter."""
    if len(tracks) < 3:
        raise TooFewTracksError(
            f"a rotation law needs at least 3 tracked groups, got {len(tracks)}"
        )
    sin2 = np.sin(np.radians([track.latitude for track in tracks])) ** 2
    rates = np.array([track.sidereal_rate for track in tracks])
    design = np.column_stack([np.ones_like(sin2), sin2])
    coefficients = np.linalg.lstsq(design, rates)[0]
    residuals = rates - design @ coefficients
    variance = residuals @ residuals / (len(rates) - 2)
    errors = np.sqrt(np.diag(variance * np.linalg.inv(design.T @ design)))
    return RotationLaw(
        equator_rate=float(coefficients[0]),
        equator_rate_error=float(errors[0]),
        latitude_term=float(coefficients[1]),
        latitude_term_error=float(errors[1]),
        track_count=len(tracks),
    )


def _closest_track(group: SunspotGroup, tracks: Sequence[Track]) -> Track | None:
    candidates = [
        track
        for track in tracks
        if abs(track.latitudes[-1] - group.latitude) < MATCH_LATITUDE_DEG
        and abs(_longitude_step(track, group)) < MATCH_LONGITUDE_DEG
    ]
    return min(
        candidates,
        key=lambda track: abs(_longitude_step(track, group)),
        default=None,
    )


def _longitude_step(track: Track, group: SunspotGroup) -> float:
    """Signed change in longitude, going the short way round."""
    step = group.carrington_longitude - track.longitudes[-1]
    return (step + 180) % 360 - 180
