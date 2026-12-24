"""The pixel-to-Sun conversion, checked against astropy's WCS and sunpy."""

# astropy and sunpy publish no type stubs, so pyright cannot follow the
# reference calculation in sunpy_positions.
# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false
# pyright: reportUnknownArgumentType=false, reportMissingTypeStubs=false

import math
from typing import Any

import numpy as np
import pytest
from astropy import units as u
from astropy.coordinates import SkyCoord
from astropy.wcs import WCS
from sunpy.coordinates import HeliographicStonyhurst, Helioprojective

from ptissunspot.geometry import DiskGeometry, Floats

RSUN_REF_M = 696_000_000.0
DSUN_OBS_M = 147_945_000_000.0
RSUN_OBS_ARCSEC = math.degrees(math.asin(RSUN_REF_M / DSUN_OBS_M)) * 3600

# hmi.Ic_720s frames are stored about 180 degrees from solar north up, so a
# sign error in the rotation mirrors every position. The odd angle covers the
# terms that vanish at 180.
ROTATIONS = [180.0136, 0.0, 37.5]


def hmi_geometry(rotation_deg: float) -> DiskGeometry:
    return DiskGeometry(
        crpix1=2042.61,
        crpix2=2054.93,
        cdelt_arcsec=0.504,
        crota2_deg=rotation_deg,
        rsun_obs_arcsec=RSUN_OBS_ARCSEC,
        crlt_obs_deg=2.887737,
        crln_obs_deg=211.4,
    )


def sunpy_positions(
    geometry: DiskGeometry, x: Floats, y: Floats
) -> tuple[Floats, Floats]:
    wcs: Any = WCS(naxis=2)
    wcs.wcs.ctype = ["HPLN-TAN", "HPLT-TAN"]
    wcs.wcs.cunit = ["arcsec", "arcsec"]
    wcs.wcs.cdelt = [geometry.cdelt_arcsec, geometry.cdelt_arcsec]
    wcs.wcs.crpix = [geometry.crpix1, geometry.crpix2]
    wcs.wcs.crval = [0.0, 0.0]
    wcs.wcs.crota = [0.0, geometry.crota2_deg]
    tx_deg, ty_deg = wcs.wcs_pix2world(x, y, 0)
    # wcslib returns longitudes in 0..360.
    tx_deg = (np.asarray(tx_deg) + 180.0) % 360.0 - 180.0
    observer: Any = SkyCoord(
        0 * u.deg,
        geometry.crlt_obs_deg * u.deg,
        DSUN_OBS_M * u.m,
        frame=HeliographicStonyhurst(obstime="2026-11-14T23:12:00"),
    )
    on_sky: Any = SkyCoord(
        tx_deg * u.deg,
        ty_deg * u.deg,
        frame=Helioprojective(
            observer=observer,
            obstime="2026-11-14T23:12:00",
            rsun=RSUN_REF_M * u.m,
        ),
    )
    on_sun = on_sky.transform_to(HeliographicStonyhurst(obstime="2026-11-14T23:12:00"))
    return on_sun.lat.to_value(u.deg), on_sun.lon.to_value(u.deg)


@pytest.mark.parametrize("rotation_deg", ROTATIONS)
def test_pixel_positions_agree_with_sunpy(rotation_deg: float) -> None:
    geometry = hmi_geometry(rotation_deg)
    radius_px = RSUN_OBS_ARCSEC / 0.504
    angle = np.linspace(0, 2 * np.pi, 24, endpoint=False)
    # Centre, mid-disk and 99% of the way to the limb.
    r = np.repeat([0.0, 0.5, 0.99], 24) * radius_px
    x = geometry.crpix1 - 1 + r * np.cos(np.tile(angle, 3))
    y = geometry.crpix2 - 1 + r * np.sin(np.tile(angle, 3))

    latitude, longitude = geometry.pixel_to_heliographic(x, y)

    expected_latitude, expected_longitude = sunpy_positions(geometry, x, y)
    np.testing.assert_allclose(latitude, expected_latitude, atol=1e-6)
    np.testing.assert_allclose(longitude, expected_longitude, atol=1e-6)


@pytest.mark.parametrize("rotation_deg", ROTATIONS)
def test_heliographic_to_pixel_inverts_pixel_to_heliographic(
    rotation_deg: float,
) -> None:
    geometry = hmi_geometry(rotation_deg)
    latitude = np.array([0.0, 23.0, -31.0, 8.0])
    longitude = np.array([0.0, 53.0, -72.0, -5.0])

    x, y = geometry.heliographic_to_pixel(latitude, longitude)
    back_latitude, back_longitude = geometry.pixel_to_heliographic(x, y)

    np.testing.assert_allclose(back_latitude, latitude, atol=1e-9)
    np.testing.assert_allclose(back_longitude, longitude, atol=1e-9)


def test_pixels_off_the_disk_have_no_position() -> None:
    geometry = hmi_geometry(180.0136)
    latitude, longitude = geometry.pixel_to_heliographic(
        np.array([3.0]), np.array([3.0])
    )
    assert np.isnan(latitude).all()
    assert np.isnan(longitude).all()


def test_pixel_areas_within_60_degrees_of_centre_cover_half_a_hemisphere() -> None:
    # A spherical cap of angular radius 60 degrees has area 1 - cos(60) = 0.5
    # hemispheres, whatever the viewing distance.
    geometry = DiskGeometry(
        crpix1=512.5,
        crpix2=512.5,
        cdelt_arcsec=2.016,
        crota2_deg=0.0,
        rsun_obs_arcsec=RSUN_OBS_ARCSEC,
        crlt_obs_deg=0.0,
        crln_obs_deg=0.0,
    )
    y, x = np.mgrid[0:1024, 0:1024]
    latitude, longitude = np.radians(geometry.pixel_to_heliographic(x, y))
    cap = np.cos(latitude) * np.cos(longitude) > 0.5

    area = geometry.pixel_area_msh(x[cap], y[cap]).sum()

    assert area == pytest.approx(500_000, rel=1e-3)
