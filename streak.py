"""Streak counter with atomic state writes."""

import json
import logging
import os
import tempfile
from datetime import date
from pathlib import Path
from typing import Tuple

logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).parent
STATE_FILE = BASE_DIR / "state.json"

_DEFAULT_STATE = {
    "current_day": 0,
    "last_run_date": None,
    "sent_ids": [],
}


def load_state() -> dict:
    """Read state.json or return default state."""
    if not STATE_FILE.exists():
        return dict(_DEFAULT_STATE)
    try:
        data = json.loads(STATE_FILE.read_text())
        # Ensure all keys are present
        state = dict(_DEFAULT_STATE)
        state.update(data)
        return state
    except Exception as exc:
        logger.warning("Could not read state.json (%s); using defaults.", exc)
        return dict(_DEFAULT_STATE)


def compute_new_streak(state: dict) -> Tuple[int, bool]:
    """Compute the next day number and whether the script already ran today.

    Returns:
        (new_day, already_ran)
        - already_ran=True means the script already ran today; caller should exit
        - new_day: incremented day counter (or reset to 1 if streak broken)
    """
    today = str(date.today())
    last_run = state.get("last_run_date")
    current_day = state.get("current_day", 0)

    if last_run == today:
        return current_day, True

    # Always increment — never reset, regardless of how many days were missed
    new_day = current_day + 1 if current_day > 0 else 1
    return new_day, False


def save_state(day: int, sent_photo_id: str, existing_sent_ids: list) -> None:
    """Atomically write updated state to state.json.

    Appends sent_photo_id to existing sent_ids list.
    Raises on write failure so the caller can log appropriately.
    """
    today = str(date.today())
    new_sent_ids = list(existing_sent_ids) + [sent_photo_id]

    new_state = {
        "current_day": day,
        "last_run_date": today,
        "sent_ids": new_sent_ids,
    }

    # Atomic write: write to temp file in same directory, then rename
    dir_ = STATE_FILE.parent
    fd, tmp_path = tempfile.mkstemp(dir=str(dir_), suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(new_state, f, indent=2)
        os.replace(tmp_path, str(STATE_FILE))
    except Exception:
        # Clean up temp file if rename failed
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise


