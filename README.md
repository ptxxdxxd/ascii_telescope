# PTisSUNSPOT

[![CI](https://github.com/ptxxdxxd/ascii_telescope/actions/workflows/ci.yml/badge.svg)](https://github.com/ptxxdxxd/ascii_telescope/actions/workflows/ci.yml)

Finds sunspots in images from NASA's Solar Dynamics Observatory, measures where they are and how big they are, and checks the answers against NOAA's daily sunspot list.

![Close-up of a sunspot group drawn with coloured terminal cells: two large irregular spots with black centres and brown rims, smaller spots around them, and a table of the six groups in the image](docs/close-up.png)

This is the command's own output, in a terminal 110 columns wide: region 12192 on 24 October 2014, which NOAA called the [biggest in two solar cycles](https://www.swpc.noaa.gov/node/222). Areas are in millionths of a solar hemisphere (msh), the unit NOAA uses. 100 msh is about 300 million square kilometres, a little over half the surface of the Earth.

## Install

Needs [uv](https://docs.astral.sh/uv/) and Python 3.12 or newer.

```
uv tool install git+https://github.com/ptxxdxxd/ascii_telescope
```

## Use

List the sunspot groups in the image nearest a date, or in the newest one if you leave the date out:

```
$ ptissunspot spots --date 2026-12-10
2026-12-10 00:00 TAI, 3 sunspot groups
 #  position  Carrington  extent  area (msh)  umbra  spots
 1  S03W19         110.2     7.7         387     69      7
 2  S11W07          98.3     5.4          81     11      7
 3  N15W48         139.0     2.9           9      1      2
```

`--json` prints the same groups with unrounded numbers. Positions use NOAA's notation, so S03W19 is 3 degrees south and 19 degrees west of the centre of the disk. Carrington longitude rotates with the Sun and stays nearly fixed for a group from one day to the next. Extent is degrees of longitude.

`ptissunspot view` draws the whole disk with the groups numbered, and `view --date 2014-10-24T12:00 --group 1` draws the close-up above. Piped output, `--ascii` and `NO_COLOR` give plain characters.

Each image is a 15 MB download, kept in `~/.cache/ptissunspot` (`%LOCALAPPDATA%\ptissunspot` on Windows) or wherever `--cache-dir` says. Nothing deletes them for you.

## How well it does

### Against NOAA

```
$ ptissunspot validate --from 2026-11-25 --to 2026-12-18 --regions validation/noaa_regions_2026-12-24.json
...
2026-12-18  4593  S18E16  found at S19E16  area   31, NOAA   20
2026-12-18  4594  N14E44  found at N13E44  area   35, NOAA   10
2026-12-18  4595  S01W36  missed           area    -, NOAA   10

found 62 of 68 NOAA regions in 24 images, plus 7 groups NOAA did not list
median position difference 1.3 deg
median area ratio, ours / NOAA 1.28
```

This covers the 24 days that were in both archives on 24 December 2026, scoring everything within 70 degrees of the central meridian. NOAA's list only reaches back 30 days, so the copy used here is saved in the repository, and the command runs from a clone. The six regions it missed were all listed at 10 msh, the smallest size NOAA reported in this period.

The thresholds come from published HMI work and were not adjusted to agree with NOAA. The areas come out larger. NOAA's are known to run small: Hathaway's review of [the solar cycle](https://doi.org/10.1007/lrsp-2015-4) multiplies them by 1.49 to line them up with the older Greenwich record.

### Against the Sun's rotation

The Sun turns faster at its equator than near its poles. `rotation` follows groups from day to day and fits that:

```
$ ptissunspot rotation --from 2023-01-01 --to 2023-06-30
...
sidereal rate = A + B sin^2(latitude), 142 groups
this run                      A = 14.65 +/- 0.08  B = -3.40 +/- 0.71
Howard, Gilman & Gilman 1984  A = 14.52           B = -2.84
Jha et al. 2021               A = 14.38           B = -2.72
```

Rates are in degrees per day against the stars. The slowdown with latitude agrees with both published laws within the error. The equator comes out faster than both, and is about three standard errors above Jha et al. The 74 groups followed for six days or less give 14.82 and the 68 followed for longer give 14.48, so short-lived groups account for most of it here. The errors describe scatter between groups and can't show a bias like that.

A second run, 22 June to 18 December 2026, gives A = 14.64 +/- 0.08 and B = -3.66 +/- 1.56 from 75 groups. By then the spots were all within 20 degrees of the equator, which leaves B poorly pinned down, and short tracks didn't run faster than long ones. Each run downloads about 2.7 GB.

## How it works

1. JSOC, Stanford's SDO archive, supplies the image and the pointing data for the moment it was taken.
2. The disk darkens towards its edge. The median brightness of each ring gives the quiet Sun's profile, and dividing by it lets one threshold work everywhere.
3. Pixels below 88% of the quiet Sun are spot, and below 56% are umbra. Touching pixels form a spot, and spots within 4 degrees of latitude and 7 of longitude form a group.
4. Each pixel is traced back along the line of sight to the sphere for its latitude, longitude and true area. The tests check this against [sunpy](https://sunpy.org) to a millionth of a degree.

## Limitations

- The calibrated images appear about four days late, so this can't show today's Sun.
- Nothing within about 15 degrees of the limb is measured.
- Area depends on where the penumbra is said to end. Over the validation run, a threshold of 85% gives a ratio to NOAA of 1.10, and 90% gives 1.39.
- Grouping is by distance alone. NOAA's forecasters also use magnetic data and a region's history, so they may split what this joins.
- The spot count is of separate dark patches. NOAA counts umbrae, and gave a higher number for 44 of the 62 matched regions.
- JSOC's https endpoint only offers TLS 1.0, so images and pointing data come over plain http, and nothing checks that they arrived unaltered.
- Measuring an image takes about 1 GB of memory.

## Development

```
git clone https://github.com/ptxxdxxd/ascii_telescope
cd ascii_telescope
uv sync --locked
uv run ruff format --check
uv run ruff check
uv run pyright
uv run pytest
```

This began in July 2025 as my first repository, a script that drew the Sun in ASCII. It was rebuilt from scratch in late 2026, and the original is still in the history.

Image data courtesy of NASA/SDO and the HMI science team. Region data from NOAA's Space Weather Prediction Center.

## License

MIT. See [LICENSE](LICENSE).

```
   .-------.
  /         \
 |  ()   ()  |
 |     ^     |
  \  |||||  /
   '-.___.-'
    PTisDEV
```
