import argparse
from collections.abc import Sequence
from importlib.metadata import version


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="ptissunspot",
        description="Find and measure sunspots in SDO/HMI continuum images.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {version('ptissunspot')}",
    )
    parser.parse_args(argv)
    parser.print_help()
    return 0
