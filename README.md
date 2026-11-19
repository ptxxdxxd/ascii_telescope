# PTisSUNSPOT

Finds and measures sunspots in SDO/HMI continuum images. The rebuild is in progress on this branch and there are no measurement commands yet.

## Development

Needs [uv](https://docs.astral.sh/uv/). These are the checks CI runs:

```
uv sync --locked
uv run ruff format --check
uv run ruff check
uv run pyright
uv run pytest
```
