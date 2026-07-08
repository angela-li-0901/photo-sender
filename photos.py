"""Local folder photo selection with GPS retry loop."""

import logging
import random
from datetime import datetime
from pathlib import Path
from typing import List, Tuple

from geocoding import extract_gps_from_exif, extract_gps_from_sidecar, GPSCoords

logger = logging.getLogger(__name__)

SUPPORTED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".heic", ".tiff", ".tif"}


class NoGeotaggedPhotoError(Exception):
    """Raised when no photo with GPS data is found after max retries."""


def pick_photo_with_gps(
    photos_dir: str,
    sent_ids: List[str],
    max_retries: int,
) -> Tuple[dict, GPSCoords, bytes]:
    """Select a random unsent geotagged photo from a local directory.

    Returns (media_item, gps_coords, image_bytes).
    Raises NoGeotaggedPhotoError if none found after max_retries.
    Mutates sent_ids in-place to [] if album cycle resets.

    media_item dict has keys:
        id            - relative filename used as stable ID
        creationTime  - ISO datetime string (from EXIF or file mtime)
    """
    folder = Path(photos_dir)
    if not folder.exists():
        raise ValueError(f"photos_dir does not exist: {photos_dir}")

    all_files = [
        p for p in folder.rglob("*")
        if p.is_file() and p.suffix.lower() in SUPPORTED_EXTENSIONS
    ]

    if not all_files:
        raise ValueError(f"No supported image files found in: {photos_dir}")

    # Use relative path as stable ID
    all_ids = [str(p.relative_to(folder)) for p in all_files]
    id_to_path = dict(zip(all_ids, all_files))

    candidates = [fid for fid in all_ids if fid not in sent_ids]

    if not candidates:
        logger.warning(
            "All %d photos have been sent. Resetting sent_ids and cycling from the beginning.",
            len(all_ids),
        )
        sent_ids.clear()
        candidates = list(all_ids)

    random.shuffle(candidates)

    for attempt, photo_id in enumerate(candidates[:max_retries], start=1):
        path = id_to_path[photo_id]
        logger.debug("Attempt %d/%d: checking %s for GPS", attempt, max_retries, photo_id)

        try:
            image_bytes = path.read_bytes()
        except OSError as exc:
            logger.warning("Could not read %s: %s", path, exc)
            continue

        gps = extract_gps_from_exif(image_bytes) or extract_gps_from_sidecar(path)
        if gps:
            logger.info("Found GPS in %s on attempt %d", photo_id, attempt)
            creation_time = _get_creation_time(image_bytes, path)
            media_item = {"id": photo_id, "creationTime": creation_time}
            return media_item, gps, image_bytes

        logger.debug("%s has no GPS EXIF data, trying next.", photo_id)

    raise NoGeotaggedPhotoError(
        f"No geotagged photo found after checking {min(max_retries, len(candidates))} candidates."
    )


def _get_creation_time(image_bytes: bytes, path: Path) -> str:
    """Extract the photo's taken time.

    Priority:
      1. Google Photos sidecar JSON  photoTakenTime  (most reliable for Takeout exports)
      2. EXIF DateTimeOriginal / DateTime
      3. File modification time (last resort — reflects export date, not capture date)
    """
    import io
    import json
    from PIL import Image
    from geocoding import _SIDECAR_SUFFIXES

    # 1. Sidecar JSON
    for suffix in _SIDECAR_SUFFIXES:
        sidecar = path.parent / (path.name + suffix)
        if sidecar.exists():
            try:
                data = json.loads(sidecar.read_text(encoding="utf-8"))
                ts = data.get("photoTakenTime", {}).get("timestamp")
                if ts:
                    dt = datetime.utcfromtimestamp(int(ts))
                    return dt.isoformat() + "Z"
            except Exception:
                pass
            break  # found sidecar but couldn't parse — don't keep searching

    # 2. EXIF
    try:
        img = Image.open(io.BytesIO(image_bytes))
        exif = img._getexif()
        if exif:
            for tag in (36867, 306):  # DateTimeOriginal, DateTime
                val = exif.get(tag)
                if val:
                    dt = datetime.strptime(val, "%Y:%m:%d %H:%M:%S")
                    return dt.isoformat() + "Z"
    except Exception:
        pass

    # 3. File mtime
    mtime = path.stat().st_mtime
    return datetime.fromtimestamp(mtime).isoformat() + "Z"
