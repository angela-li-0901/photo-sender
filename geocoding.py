"""EXIF GPS extraction, sidecar JSON fallback, and Google Maps reverse geocoding."""

import io
import json
import logging
from pathlib import Path
from typing import Optional, Tuple

import googlemaps
from PIL import Image
from PIL.ExifTags import TAGS, GPSTAGS

logger = logging.getLogger(__name__)

GPSCoords = Tuple[float, float]  # (latitude, longitude)

# Google Photos Takeout sidecar suffixes, in priority order
_SIDECAR_SUFFIXES = (
    ".supplemental-metadata.json",
    ".suppl.json",
    ".supp.json",
)


def extract_gps_from_exif(image_bytes: bytes) -> Optional[GPSCoords]:
    """Extract GPS coordinates from image EXIF data.

    Returns (latitude, longitude) in decimal degrees, or None if not found.
    """
    try:
        img = Image.open(io.BytesIO(image_bytes))
        exif_data = img._getexif()
        if not exif_data:
            return None

        gps_info_raw = exif_data.get(34853)  # GPSInfo tag
        if not gps_info_raw:
            return None

        gps_info = {GPSTAGS.get(k, k): v for k, v in gps_info_raw.items()}

        lat = _dms_to_decimal(gps_info.get("GPSLatitude"), gps_info.get("GPSLatitudeRef"))
        lon = _dms_to_decimal(gps_info.get("GPSLongitude"), gps_info.get("GPSLongitudeRef"))

        if lat is None or lon is None:
            return None

        return (lat, lon)

    except Exception as exc:
        logger.debug("EXIF extraction failed: %s", exc)
        return None


def extract_gps_from_sidecar(image_path: Path) -> Optional[GPSCoords]:
    """Extract GPS coordinates from a Google Photos Takeout sidecar JSON.

    Tries each known sidecar suffix in order. Returns (lat, lon) or None.
    Skips entries where both lat and lon are 0.0 (no location recorded).
    """
    for suffix in _SIDECAR_SUFFIXES:
        sidecar = image_path.parent / (image_path.name + suffix)
        if not sidecar.exists():
            continue
        try:
            data = json.loads(sidecar.read_text(encoding="utf-8"))
            geo = data.get("geoData") or data.get("geoDataExif") or {}
            lat = float(geo.get("latitude", 0.0))
            lon = float(geo.get("longitude", 0.0))
            if lat == 0.0 and lon == 0.0:
                logger.debug("Sidecar %s has no location (0,0)", sidecar.name)
                return None
            logger.debug("GPS from sidecar %s: (%f, %f)", sidecar.name, lat, lon)
            return (lat, lon)
        except Exception as exc:
            logger.debug("Sidecar read failed for %s: %s", sidecar, exc)

    return None


def _dms_to_decimal(dms, ref) -> Optional[float]:
    """Convert degrees/minutes/seconds rationals to decimal degrees."""
    if not dms or not ref:
        return None
    try:
        degrees = float(dms[0])
        minutes = float(dms[1])
        seconds = float(dms[2])
        decimal = degrees + minutes / 60.0 + seconds / 3600.0
        if ref in ("S", "W"):
            decimal = -decimal
        return decimal
    except (TypeError, ZeroDivisionError, IndexError) as exc:
        logger.debug("DMS conversion failed: %s", exc)
        return None


def reverse_geocode(lat: float, lon: float, api_key: str) -> str:
    """Reverse geocode coordinates to a location string.

    Returns "City, State, Country" format where components are available,
    falling back gracefully if some are missing.
    City resolves via locality → administrative_area_level_2 →
    administrative_area_level_1. State uses the short name (e.g. "MO").
    Country uses the short name (e.g. "US").
    """
    try:
        client = googlemaps.Client(key=api_key)
        results = client.reverse_geocode((lat, lon))

        if not results:
            logger.warning("Reverse geocode returned no results for (%f, %f)", lat, lon)
            return "Unknown Location"

        # Build a flat map of component type → component from all results
        comp_by_type: dict = {}
        for result in results:
            for component in result.get("address_components", []):
                for t in component.get("types", []):
                    if t not in comp_by_type:
                        comp_by_type[t] = component

        # Determine city
        city = None
        city_type = None
        for preferred_type in ("locality", "administrative_area_level_2", "administrative_area_level_1"):
            if preferred_type in comp_by_type:
                city = comp_by_type[preferred_type]["long_name"]
                city_type = preferred_type
                break

        # State — skip if already used as city to avoid duplication
        state = None
        if city_type != "administrative_area_level_1" and "administrative_area_level_1" in comp_by_type:
            state = comp_by_type["administrative_area_level_1"]["short_name"]

        country = comp_by_type.get("country", {}).get("short_name")

        parts = [p for p in (city, state, country) if p]
        if parts:
            return ", ".join(parts)

        logger.warning("No location found in geocode results for (%f, %f)", lat, lon)
        return "Unknown Location"

    except Exception as exc:
        logger.error("Reverse geocoding failed for (%f, %f): %s", lat, lon, exc)
        raise
