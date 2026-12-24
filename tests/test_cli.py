import json
from dataclasses import replace
from datetime import datetime, timedelta
from importlib.metadata import entry_points, version
from pathlib import Path

import pytest
from synthetic_sun import PlantedSpot, full_disk_geometry, render_sun

from ptissunspot import cli, survey
from ptissunspot.cli import main
from ptissunspot.geometry import Floats
from ptissunspot.jsoc import ContinuumRecord, NoImageError

REGIONS = Path(__file__).parents[1] / "validation" / "noaa_regions_2026-12-24.json"


class SyntheticArchive:
    """Stands in for JSOC with two spots that rotate from day to day."""

    missing = datetime(2026, 12, 12)

    def closest_record(self, when: datetime) -> ContinuumRecord:
        if when == self.missing:
            raise NoImageError(f"no usable HMI image within 3 hours of {when}")
        # The central meridian moves back through Carrington longitude as the
        # spots move west, so each spot keeps its Carrington longitude.
        geometry = replace(
            full_disk_geometry(), crln_obs_deg=(78.2 - self.degrees_turned(when)) % 360
        )
        return ContinuumRecord(when, "/SUM0/continuum.fits", geometry)

    def degrees_turned(self, when: datetime) -> float:
        return 13.2 * ((when - datetime(2026, 12, 11)) / timedelta(days=1))

    def latest_record(self) -> ContinuumRecord:
        return self.closest_record(datetime(2026, 12, 11))

    def load_image(self, record: ContinuumRecord, cache_dir: Path) -> Floats:
        west = self.degrees_turned(record.observed)
        # Where NOAA had regions 4587 and 4588 at the end of 10 December.
        spots = [
            PlantedSpot(-3.0, 32.0 + west, 2.0, 0.8),
            PlantedSpot(-11.0, 19.0 + west, 1.0),
        ]
        return render_sun(record.geometry, spots)


@pytest.fixture(autouse=True)
def archive(monkeypatch: pytest.MonkeyPatch) -> None:
    synthetic = SyntheticArchive()
    for module in (cli, survey):
        monkeypatch.setattr(module, "closest_record", synthetic.closest_record)
        monkeypatch.setattr(module, "load_image", synthetic.load_image)
    monkeypatch.setattr(cli, "latest_record", synthetic.latest_record)


def test_console_script_resolves_to_cli_main() -> None:
    # The July 2025 prototype registered `telescope=telescope:main`, a module
    # that never existed, so the installed command failed on first run.
    (script,) = entry_points(group="console_scripts", name="ptissunspot")
    assert script.load() is main


def test_version_flag_prints_installed_version(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as exit_info:
        main(["--version"])
    assert exit_info.value.code == 0
    assert capsys.readouterr().out == f"ptissunspot {version('ptissunspot')}\n"


@pytest.mark.parametrize(
    ("arguments", "complaint"),
    [
        ([], "required: command"),
        (["spots", "--date", "yesterday"], "expected YYYY-MM-DD"),
        (["spots", "--date", "2026-12-11T00:00+01:00"], "without a UTC offset"),
        (["rotation", "--from", "2026-12-11"], "required: --to"),
        (
            ["rotation", "--from", "2026-12-11", "--to", "2026-12-01"],
            "--to is before --from",
        ),
    ],
)
def test_bad_arguments_exit_with_usage_error(
    arguments: list[str], complaint: str, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as exit_info:
        main(arguments)
    assert exit_info.value.code == 2
    assert complaint in capsys.readouterr().err


def test_spots_lists_groups_largest_first(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["spots", "--date", "2026-12-11"]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == "2026-12-11 00:00 TAI, 2 sunspot groups"
    assert [line.split()[:2] for line in lines[2:]] == [
        ["1", "S03W32"],
        ["2", "S11W19"],
    ]


def test_spots_json_has_the_same_groups(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["spots", "--json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["observed_tai"] == "2026-12-11T00:00:00"
    assert [round(group["latitude"]) for group in report["groups"]] == [-3, -11]


def test_missing_image_is_one_line_on_stderr(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["spots", "--date", "2026-12-12"]) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.startswith("ptissunspot: no usable HMI image")
    assert captured.err.count("\n") == 1


def test_interrupt_exits_without_a_traceback(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def interrupted() -> ContinuumRecord:
        raise KeyboardInterrupt

    monkeypatch.setattr(cli, "latest_record", interrupted)
    assert main(["spots"]) == 130
    assert capsys.readouterr().err == ""


def test_view_is_plain_text_when_piped(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["view"]) == 0
    assert "\x1b" not in capsys.readouterr().out


def test_view_of_a_group_that_is_not_there(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["view", "--group", "3"]) == 1
    assert "no group 3: this image has 2" in capsys.readouterr().err


def test_validate_scores_groups_against_saved_regions(
    capsys: pytest.CaptureFixture[str],
) -> None:
    dates = ["--from", "2026-12-10", "--to", "2026-12-10"]
    assert main(["validate", *dates, "--regions", str(REGIONS)]) == 0
    output = capsys.readouterr().out
    # 4590 is on NOAA's list for the day but not in the synthetic image.
    assert "4590  N15W60  missed" in output
    assert "found 2 of 3 NOAA regions" in output


def test_validate_outside_the_region_list_is_an_error(
    capsys: pytest.CaptureFixture[str],
) -> None:
    dates = ["--from", "2026-10-01", "--to", "2026-10-02"]
    assert main(["validate", *dates, "--regions", str(REGIONS)]) == 1
    assert "covers 2026-11-25 to 2026-12-24" in capsys.readouterr().err


def test_rotation_skips_a_day_without_an_image(
    capsys: pytest.CaptureFixture[str], caplog: pytest.LogCaptureFixture
) -> None:
    dates = ["--from", "2026-12-08", "--to", "2026-12-13"]
    # Two spots are not enough for a law, which is the error reported.
    assert main(["rotation", *dates]) == 1
    assert "at least 3 tracked groups, got 2" in capsys.readouterr().err
    assert "skipping 2026-12-12" in caplog.text
