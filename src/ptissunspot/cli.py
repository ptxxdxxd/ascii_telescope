import argparse
import json
import logging
import os
import shutil
import sys
from collections.abc import Sequence
from dataclasses import asdict
from datetime import date, datetime, timedelta
from importlib.metadata import version
from pathlib import Path

from ptissunspot.detection import SunspotGroup, find_groups
from ptissunspot.errors import PtissunspotError
from ptissunspot.jsoc import closest_record, latest_record, load_image
from ptissunspot.noaa import NoaaError, fetch_regions, parse_regions
from ptissunspot.rotation import fit_rotation, track_groups
from ptissunspot.survey import measure_days
from ptissunspot.terminal_view import draw_disk, draw_group
from ptissunspot.validation import DayComparison, match_regions, summarize

# Sidereal degrees per day from sunspots, as (source, A, B).
PUBLISHED_LAWS = [
    ("Howard, Gilman & Gilman 1984", 14.522, -2.84),
    ("Jha et al. 2021", 14.381, -2.72),
]


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    if "last" in args and args.last < args.first:
        parser.error("--to is before --from")
    logging.basicConfig(format="ptissunspot: %(message)s", level=logging.WARNING)
    try:
        args.run(args)
    except (PtissunspotError, OSError) as error:
        print(f"ptissunspot: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        # The shell's convention for a process ended by Ctrl+C.
        return 130
    return 0


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ptissunspot",
        description="Find and measure sunspots in SDO/HMI continuum images.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {version('ptissunspot')}",
    )
    commands = parser.add_subparsers(required=True, metavar="command")

    cache = argparse.ArgumentParser(add_help=False)
    cache.add_argument(
        "--cache-dir",
        type=Path,
        default=_default_cache_dir(),
        help="where downloaded images are kept (default: %(default)s)",
    )
    one_image = argparse.ArgumentParser(add_help=False)
    one_image.add_argument(
        "--date",
        type=_moment,
        metavar="YYYY-MM-DD[THH:MM]",
        help="use the image nearest this time, in TAI (default: the newest)",
    )
    date_range = argparse.ArgumentParser(add_help=False)
    for flag, name in (("--from", "first"), ("--to", "last")):
        date_range.add_argument(
            flag, dest=name, type=_day, required=True, metavar="YYYY-MM-DD"
        )

    spots = commands.add_parser(
        "spots", parents=[one_image, cache], help="list the sunspot groups in an image"
    )
    spots.add_argument("--json", action="store_true", help="print JSON, not a table")
    spots.set_defaults(run=_run_spots)

    view = commands.add_parser(
        "view", parents=[one_image, cache], help="draw the Sun in the terminal"
    )
    view.add_argument(
        "--group", type=int, metavar="N", help="close-up of group N from the list"
    )
    view.add_argument(
        "--ascii", action="store_true", help="draw with characters, not colours"
    )
    view.set_defaults(run=_run_view)

    validate = commands.add_parser(
        "validate",
        parents=[date_range, cache],
        help="compare detections with NOAA's region list",
    )
    validate.add_argument(
        "--regions",
        type=Path,
        metavar="FILE",
        help="a saved copy of NOAA's list (default: download the last 30 days)",
    )
    validate.set_defaults(run=_run_validate)

    rotation = commands.add_parser(
        "rotation",
        parents=[date_range, cache],
        help="measure the Sun's rotation at each latitude",
    )
    rotation.set_defaults(run=_run_rotation)
    return parser


def _run_spots(args: argparse.Namespace) -> None:
    record = closest_record(args.date) if args.date else latest_record()
    groups = find_groups(load_image(record, args.cache_dir), record.geometry)
    if args.json:
        report = {
            "observed_tai": record.observed.isoformat(),
            "groups": [asdict(group) for group in groups],
        }
        print(json.dumps(report, indent=2))
    else:
        print("\n".join(_group_table(record.observed, groups)))


def _run_view(args: argparse.Namespace) -> None:
    record = closest_record(args.date) if args.date else latest_record()
    image = load_image(record, args.cache_dir)
    groups = find_groups(image, record.geometry)
    colour = sys.stdout.isatty() and not args.ascii and "NO_COLOR" not in os.environ
    table = _group_table(record.observed, groups)
    columns, lines = shutil.get_terminal_size()
    # One line is left for the shell prompt.
    rows = max(lines - len(table) - 1, 10)
    if args.group is None:
        picture = draw_disk(
            image, record.geometry, groups, columns, rows, colour=colour
        )
    else:
        number: int = args.group
        if not 1 <= number <= len(groups):
            raise PtissunspotError(f"no group {number}: this image has {len(groups)}")
        picture = draw_group(
            image, record.geometry, groups[number - 1], columns, rows, colour=colour
        )
    print("\n".join([*picture, *table]))


def _run_validate(args: argparse.Namespace) -> None:
    saved = args.regions.read_bytes() if args.regions else fetch_regions()
    regions = parse_regions(saved)
    covered = sorted({region.observed for region in regions})
    if not covered or args.first < covered[0] or args.last > covered[-1]:
        extent = f"covers {covered[0]} to {covered[-1]}" if covered else "is empty"
        raise NoaaError(f"NOAA's region list {extent}")
    # NOAA's positions hold at 24:00, which is 00:00 on the next date.
    one_day = timedelta(days=1)
    days: list[DayComparison] = []
    for observed, groups in measure_days(
        args.first + one_day, args.last + one_day, args.cache_dir
    ):
        listed_on = (observed - timedelta(hours=12)).date()
        day = match_regions(
            groups, [region for region in regions if region.observed == listed_on]
        )
        days.append(day)
        print("\n".join(_comparison_table(listed_on, day)))
    summary = summarize(days)
    print(
        f"\nfound {summary.matched} of {summary.regions} NOAA regions"
        f" in {len(days)} images, plus {summary.unlisted} groups NOAA did not list"
    )
    print(f"median position difference {summary.median_separation_deg:.1f} deg")
    print(f"median area ratio, ours / NOAA {summary.median_area_ratio:.2f}")


def _run_rotation(args: argparse.Namespace) -> None:
    total = (args.last - args.first).days + 1
    frames: list[tuple[datetime, list[SunspotGroup]]] = []
    for frame in measure_days(args.first, args.last, args.cache_dir):
        frames.append(frame)
        # Months of images take minutes, with nothing to print until the end.
        if sys.stderr.isatty():
            print(f"\r{len(frames)} of {total} images", end="", file=sys.stderr)
    if sys.stderr.isatty():
        print(file=sys.stderr)
    tracks = track_groups(frames)
    law = fit_rotation(tracks)
    print("latitude  days  deg/day")
    for track in sorted(tracks, key=lambda track: track.latitude, reverse=True):
        days = track.days[-1] - track.days[0]
        print(f"{track.latitude:8.1f}  {days:4.0f}  {track.sidereal_rate:7.2f}")
    print(f"\nsidereal rate = A + B sin^2(latitude), {law.track_count} groups")
    print(
        f"{'this run':30}"
        f"A = {law.equator_rate:.2f} +/- {law.equator_rate_error:.2f}  "
        f"B = {law.latitude_term:.2f} +/- {law.latitude_term_error:.2f}"
    )
    for source, equator_rate, latitude_term in PUBLISHED_LAWS:
        print(f"{source:30}A = {equator_rate:.2f}           B = {latitude_term:.2f}")


def _group_table(observed: datetime, groups: Sequence[SunspotGroup]) -> list[str]:
    plural = "" if len(groups) == 1 else "s"
    title = f"{observed:%Y-%m-%d %H:%M} TAI, {len(groups)} sunspot group{plural}"
    if not groups:
        return [title]
    return [
        title,
        " #  position  Carrington  extent  area (msh)  umbra  spots",
        *(
            f"{number:2}  {_position(group.latitude, group.longitude):8}"
            f"  {group.carrington_longitude:10.1f}  {group.extent_deg:6.1f}"
            f"  {group.area_msh:10.0f}  {group.umbra_area_msh:5.0f}"
            f"  {group.spot_count:5}"
            for number, group in enumerate(groups, start=1)
        ),
    ]


def _comparison_table(listed_on: date, day: DayComparison) -> list[str]:
    return [
        *(
            f"{listed_on}  {match.region.number}"
            f"  {_position(match.region.latitude, match.region.longitude)}"
            f"  found at {_position(match.group.latitude, match.group.longitude)}"
            f"  area {match.group.area_msh:4.0f}, NOAA {match.region.area_msh:4}"
            for match in day.matches
        ),
        *(
            f"{listed_on}  {region.number}"
            f"  {_position(region.latitude, region.longitude)}"
            f"  missed           area    -, NOAA {region.area_msh:4}"
            for region in day.missed
        ),
        *(
            f"{listed_on}     -       -  found at"
            f" {_position(group.latitude, group.longitude)}"
            f"  area {group.area_msh:4.0f}, not on NOAA's list"
            for group in day.unlisted
        ),
    ]


def _position(latitude: float, longitude: float) -> str:
    """NOAA's notation: S03W32."""
    north_south = "N" if latitude >= 0 else "S"
    east_west = "W" if longitude >= 0 else "E"
    return f"{north_south}{abs(latitude):02.0f}{east_west}{abs(longitude):02.0f}"


def _default_cache_dir() -> Path:
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")
    else:
        base = os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")
    return Path(base) / "ptissunspot"


def _day(text: str) -> date:
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"expected YYYY-MM-DD, got {text!r}") from None


def _moment(text: str) -> datetime:
    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        raise argparse.ArgumentTypeError(
            f"expected YYYY-MM-DD or YYYY-MM-DDTHH:MM, got {text!r}"
        ) from None
    if moment.tzinfo is not None:
        raise argparse.ArgumentTypeError(
            f"times are TAI, written without a UTC offset, got {text!r}"
        )
    return moment
