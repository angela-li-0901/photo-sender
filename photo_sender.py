"""Daily photo email sender — main entry point and orchestration."""

import argparse
import json
import logging
import logging.handlers
import sys
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).parent

# ---------------------------------------------------------------------------
# Logging setup (must happen before any module-level logger calls)
# ---------------------------------------------------------------------------

def setup_logging(log_level: str) -> None:
    level = getattr(logging, log_level.upper(), logging.INFO)
    log_file = BASE_DIR / "photo_sender.log"

    rotating = logging.handlers.RotatingFileHandler(
        log_file, maxBytes=5 * 1024 * 1024, backupCount=3, encoding="utf-8"
    )
    rotating.setLevel(level)

    console = logging.StreamHandler(sys.stdout)
    console.setLevel(level)

    fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    rotating.setFormatter(fmt)
    console.setFormatter(fmt)

    root = logging.getLogger()
    root.setLevel(level)
    root.addHandler(rotating)
    root.addHandler(console)


logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Config loading
# ---------------------------------------------------------------------------

REQUIRED_CONFIG_KEYS = [
    "photos_dir",
    "recipient_email",
    "sender_email",
    "maps_api_key",
]

CONFIG_FILE = BASE_DIR / "config.json"


def load_config() -> dict:
    if not CONFIG_FILE.exists():
        logger.critical("config.json not found at %s", CONFIG_FILE)
        sys.exit(1)

    try:
        config = json.loads(CONFIG_FILE.read_text())
    except json.JSONDecodeError as exc:
        logger.critical("config.json is not valid JSON: %s", exc)
        sys.exit(1)

    missing = [k for k in REQUIRED_CONFIG_KEYS if not config.get(k)]
    if missing:
        logger.critical("Missing required config keys: %s", missing)
        sys.exit(1)

    placeholder_keys = [
        k for k in REQUIRED_CONFIG_KEYS
        if isinstance(config.get(k), str) and config.get(k, "").startswith("YOUR_")
    ]
    if placeholder_keys:
        logger.critical(
            "Config keys still contain placeholder values: %s. "
            "Edit config.json before running.",
            placeholder_keys,
        )
        sys.exit(1)

    config.setdefault("max_retries", 10)
    config.setdefault("log_level", "INFO")
    return config


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Send a daily geotagged photo by email.")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Run all steps except sending the email and saving state.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Bypass the 'already ran today' idempotency check.",
    )
    return parser.parse_args()


def build_subject(day: int, location: str, photo_date: datetime) -> str:
    month_name = photo_date.strftime("%B")
    return f"Day {day} - {location} - {photo_date.day} {month_name} {photo_date.year}"


def main() -> None:
    args = parse_args()

    # Load config first (needs log_level)
    # We do a minimal load to get log_level before full validation
    raw_config = {}
    if CONFIG_FILE.exists():
        try:
            raw_config = json.loads(CONFIG_FILE.read_text())
        except Exception:
            pass

    setup_logging(raw_config.get("log_level", "INFO"))
    logger.info("=== photo_sender starting (dry_run=%s, force=%s) ===", args.dry_run, args.force)

    config = load_config()

    # Lazy imports after logging is set up
    from streak import load_state, compute_new_streak, save_state
    from auth import get_credentials
    from photos import pick_photo_with_gps, NoGeotaggedPhotoError
    from geocoding import reverse_geocode
    from email_sender import build_gmail_service, send_photo_email
    import io
    from PIL import Image
    from pillow_heif import register_heif_opener
    register_heif_opener()

    # --- Streak / idempotency check ---
    state = load_state()
    new_day, already_ran = compute_new_streak(state)

    if already_ran and not args.force:
        logger.info("Already ran today (Day %d). Exiting. Use --force to override.", state["current_day"])
        sys.exit(0)

    if already_ran and args.force:
        logger.info("--force flag set; re-running despite already ran today.")

    # --- Authentication ---
    logger.info("Authenticating...")
    creds = get_credentials()

    # --- Photos ---
    logger.info("Scanning photos directory: %s", config["photos_dir"])

    sent_ids = list(state.get("sent_ids", []))

    try:
        media_item, gps_coords, image_bytes = pick_photo_with_gps(
            config["photos_dir"],
            sent_ids,  # may be mutated in-place if album resets
            config["max_retries"],
        )
    except ValueError as exc:
        logger.error("Album error: %s", exc)
        sys.exit(1)
    except NoGeotaggedPhotoError as exc:
        logger.error("No geotagged photo found: %s", exc)
        sys.exit(1)

    photo_id = media_item["id"]
    logger.info("Selected photo ID: %s", photo_id)

    # Normalise to JPEG so email clients and the Claude API both accept it
    if photo_id.lower().endswith(".heic"):
        try:
            img = Image.open(io.BytesIO(image_bytes))
            if img.mode not in ("RGB", "L"):
                img = img.convert("RGB")
            buf = io.BytesIO()
            img.save(buf, format="JPEG", quality=90)
            image_bytes = buf.getvalue()
            logger.info("Converted HEIC to JPEG for sending")
        except Exception as exc:
            logger.warning("HEIC conversion failed: %s", exc)

    # --- Reverse geocode ---
    logger.info("Reverse geocoding GPS coords: %s", gps_coords)
    try:
        location = reverse_geocode(gps_coords[0], gps_coords[1], config["maps_api_key"])
    except Exception as exc:
        logger.error("Reverse geocoding failed: %s", exc)
        sys.exit(1)

    logger.info("Location: %s", location)

    # --- Parse photo date ---
    creation_time_str = media_item.get("creationTime", "")
    try:
        photo_date = datetime.fromisoformat(creation_time_str.replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        logger.warning("Could not parse creationTime '%s'; using today.", creation_time_str)
        photo_date = datetime.now()

    # --- Build subject ---
    subject = build_subject(new_day, location, photo_date)
    logger.info("Email subject: %s", subject)

    if args.dry_run:
        logger.info("DRY RUN — would send: \"%s\"", subject)
        logger.info("DRY RUN — state.json NOT updated.")
        print(f"\nDry run subject: {subject}")
        sys.exit(0)

    # --- Send email ---
    logger.info("Building Gmail service and sending email...")
    gmail_service = build_gmail_service(creds)

    # Derive a filename from the photo's creation time
    try:
        ts = photo_date.strftime("%Y%m%d_%H%M%S")
    except Exception:
        ts = "photo"
    filename = f"{ts}.jpg"

    try:
        send_photo_email(
            gmail_service,
            sender=config["sender_email"],
            recipient=config["recipient_email"],
            subject=subject,
            image_bytes=image_bytes,
            image_filename=filename,
        )
    except Exception as exc:
        logger.error("Failed to send email: %s. state.json NOT updated.", exc)
        sys.exit(1)

    # --- Save state (only after confirmed send) ---
    try:
        save_state(new_day, photo_id, sent_ids)
        logger.info("state.json updated: Day %d, photo %s", new_day, photo_id)
    except Exception as exc:
        logger.critical(
            "Email was sent but state.json could NOT be saved: %s. "
            "Manually update state.json to prevent duplicate send tomorrow.",
            exc,
        )
        sys.exit(2)

    logger.info("=== Done. Day %d — %s ===", new_day, location)


if __name__ == "__main__":
    main()
