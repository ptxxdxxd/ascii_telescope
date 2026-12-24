"""Draw the Sun, or one sunspot group, in a terminal."""

from collections.abc import Sequence

import numpy as np
from numpy.typing import NDArray

from ptissunspot.detection import SunspotGroup
from ptissunspot.geometry import ARCSEC_PER_RADIAN, DiskGeometry, Floats

RAMP = " .:-=+*#%@"

# Terminal cells are about twice as tall as they are wide.
CELL_ASPECT = 2

# Each drawn dot averages this many image samples in each direction, which
# keeps single granules from flickering through.
SAMPLES_PER_DOT = 8

# A close-up spans at least this many degrees at disk centre, so that small
# spots aren't blown up into a few huge squares.
MIN_CLOSE_UP_DEG = 14.0

# The view is centred on the group's centre of area, which can be well away
# from the middle of a lopsided group.
CLOSE_UP_MARGIN = 1.4

RESET = "\x1b[0m"


def draw_disk(
    image: Floats,
    geometry: DiskGeometry,
    groups: Sequence[SunspotGroup],
    columns: int,
    rows: int,
    *,
    colour: bool,
) -> list[str]:
    """The whole disk, north up and west right, groups numbered from 1."""
    columns = min(columns, rows * CELL_ASPECT)
    rows = columns // CELL_ASPECT
    half_width = 1.02 * _solar_radius(geometry)
    dots = _sample(image, geometry, (0.0, 0.0), half_width, columns, rows)
    brightness = dots / np.nanpercentile(dots, 99)
    labels: dict[tuple[int, int], str] = {}
    for number, group in enumerate(groups, start=1):
        west, north = geometry.pixel_to_sky(
            *geometry.heliographic_to_pixel(group.latitude, group.longitude)
        )
        column = int((west / half_width + 1) / 2 * columns)
        row = int((1 - north / half_width) / 2 * rows)
        # Beside the spot, so the label doesn't cover it.
        for offset, digit in enumerate(str(number)):
            labels[row, column + 2 + offset] = digit
    return _paint(brightness, labels, colour=colour)


def draw_group(
    image: Floats,
    geometry: DiskGeometry,
    group: SunspotGroup,
    columns: int,
    rows: int,
    *,
    colour: bool,
) -> list[str]:
    """A close-up centred on one group, with contrast stretched to fit."""
    west, north = geometry.pixel_to_sky(
        *geometry.heliographic_to_pixel(group.latitude, group.longitude)
    )
    span = np.radians(max(group.extent_deg * CLOSE_UP_MARGIN, MIN_CLOSE_UP_DEG))
    half_width = float(span / 2) * _solar_radius(geometry)
    dots = _sample(
        image, geometry, (float(west), float(north)), half_width, columns, rows
    )
    darkest, brightest = np.nanpercentile(dots, [0, 99])
    return _paint((dots - darkest) / (brightest - darkest), {}, colour=colour)


def _solar_radius(geometry: DiskGeometry) -> float:
    """The disk's radius in the units of pixel_to_sky."""
    return float(np.tan(geometry.rsun_obs_arcsec / ARCSEC_PER_RADIAN))


def _sample(
    image: Floats,
    geometry: DiskGeometry,
    centre: tuple[float, float],
    half_width: float,
    columns: int,
    rows: int,
) -> Floats:
    """Mean brightness of square dots, two per cell vertically, NaN off the Sun."""
    dots_down = rows * CELL_ASPECT
    dot = 2 * half_width / columns
    fine = dot / SAMPLES_PER_DOT
    across = (np.arange(columns * SAMPLES_PER_DOT) + 0.5) * fine - half_width
    down = dot * dots_down / 2 - (np.arange(dots_down * SAMPLES_PER_DOT) + 0.5) * fine
    west, north = np.meshgrid(centre[0] + across, centre[1] + down)
    x, y = geometry.sky_to_pixel(west, north)
    column = np.rint(x).astype(np.intp)
    row = np.rint(y).astype(np.intp)
    height, width = image.shape
    inside = (column >= 0) & (column < width) & (row >= 0) & (row < height)
    samples = np.full(column.shape, np.nan)
    samples[inside] = image[row[inside], column[inside]]
    # Averaging over a block that has any sky in it gives NaN, which trims
    # the ragged edge of the disk.
    blocks = samples.reshape(dots_down, SAMPLES_PER_DOT, columns, SAMPLES_PER_DOT)
    return blocks.mean(axis=(1, 3))


def _paint(
    brightness: Floats, labels: dict[tuple[int, int], str], *, colour: bool
) -> list[str]:
    level = np.clip(np.nan_to_num(brightness), 0, 1)
    upper, lower = level[0::2], level[1::2]
    if colour:
        return [
            "".join(
                _colour_cell(top, bottom, labels.get((row, column)))
                for column, (top, bottom) in enumerate(zip(*pair, strict=True))
            )
            + RESET
            for row, pair in enumerate(zip(upper, lower, strict=True))
        ]
    steps: NDArray[np.intp] = np.rint((upper + lower) / 2 * (len(RAMP) - 1)).astype(
        np.intp
    )
    return [
        "".join(
            labels.get((row, column), RAMP[step]) for column, step in enumerate(line)
        )
        for row, line in enumerate(steps)
    ]


def _colour_cell(top: float, bottom: float, label: str | None) -> str:
    """Two dots in one cell: the upper as foreground, the lower as background."""
    background = "\x1b[48;2;{};{};{}m".format(*_amber(bottom))
    if label is not None:
        return f"\x1b[1;38;2;255;255;255m{background}{label}{RESET}"
    foreground = "\x1b[38;2;{};{};{}m".format(*_amber(top))
    return f"{foreground}{background}\N{UPPER HALF BLOCK}"


def _amber(level: float) -> tuple[int, int, int]:
    """Black through orange to pale yellow, like a filtered eyepiece."""
    return int(255 * level), int(190 * level**1.4), int(90 * level**2.5)
