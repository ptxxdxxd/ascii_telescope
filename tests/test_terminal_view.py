import re

from synthetic_sun import PlantedSpot, full_disk_geometry, render_sun

from ptissunspot.detection import find_groups
from ptissunspot.terminal_view import draw_disk, draw_group

GEOMETRY = full_disk_geometry()


def test_sun_is_round_in_a_terminal_with_cells_twice_as_tall_as_wide() -> None:
    lines = draw_disk(render_sun(GEOMETRY, []), GEOMETRY, [], 80, 24, colour=False)
    inked_columns = max(len(line.strip()) for line in lines)
    inked_rows = sum(1 for line in lines if line.strip())
    assert abs(inked_columns - 2 * inked_rows) <= 2


def test_picture_fits_the_space_it_was_given() -> None:
    for columns, rows in [(80, 24), (30, 40), (200, 20)]:
        lines = draw_disk(
            render_sun(GEOMETRY, []), GEOMETRY, [], columns, rows, colour=False
        )
        assert len(lines) <= rows
        assert max(map(len, lines)) <= columns


def test_north_is_up_and_west_is_right() -> None:
    # The stored frame is upside down, so this fails if it is drawn as is.
    image = render_sun(GEOMETRY, [PlantedSpot(30.0, 40.0, 3.0, 1.5)])
    groups = find_groups(image, GEOMETRY)

    lines = draw_disk(image, GEOMETRY, groups, 80, 24, colour=False)

    (row,) = (index for index, line in enumerate(lines) if "1" in line)
    assert row < len(lines) / 2
    assert lines[row].index("1") > len(lines[row]) / 2


def test_labels_follow_the_order_of_the_groups() -> None:
    image = render_sun(
        GEOMETRY, [PlantedSpot(20.0, -30.0, 2.0), PlantedSpot(-20.0, 30.0, 3.0)]
    )
    groups = find_groups(image, GEOMETRY)
    text = "\n".join(draw_disk(image, GEOMETRY, groups, 80, 24, colour=False))
    # Largest first: the southern spot is 1 and is drawn below the other.
    assert text.index("2") < text.index("1")


def test_colour_lines_reset_the_terminal() -> None:
    lines = draw_disk(render_sun(GEOMETRY, []), GEOMETRY, [], 40, 12, colour=True)
    assert all(line.endswith("\x1b[0m") for line in lines)
    assert "\N{UPPER HALF BLOCK}" in lines[6]


def test_close_up_is_wide_enough_for_a_long_group() -> None:
    # The first version had a fixed width that cut the ends off region 12192.
    ends = [PlantedSpot(5.0, longitude, 1.5, 1.4) for longitude in (-12, -6, 0, 6, 12)]
    image = render_sun(GEOMETRY, ends)
    (group,) = find_groups(image, GEOMETRY)

    lines = draw_group(image, GEOMETRY, group, 80, 24, colour=False)

    middle = "".join(lines[len(lines) // 2])
    assert len(re.findall(r"[ .:]+", middle)) == 5


def test_group_close_up_shows_a_dark_umbra_in_the_middle() -> None:
    image = render_sun(GEOMETRY, [PlantedSpot(10.0, 20.0, 3.0, 1.5)])
    (group,) = find_groups(image, GEOMETRY)

    lines = draw_group(image, GEOMETRY, group, 60, 20, colour=False)

    middle = lines[len(lines) // 2]
    assert middle[len(middle) // 2] == " "
    assert re.search(r"[#%@]", middle[:5])
