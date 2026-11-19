from importlib.metadata import entry_points, version

import pytest

from ptissunspot.cli import main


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


def test_unknown_option_exits_with_usage_error(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as exit_info:
        main(["--no-such-option"])
    assert exit_info.value.code == 2
    assert "unrecognized arguments: --no-such-option" in capsys.readouterr().err
