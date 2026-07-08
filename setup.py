"""One-time setup helper: authenticate Gmail and verify photos directory."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from auth import get_credentials

CONFIG_FILE = Path(__file__).parent / "config.json"
SUPPORTED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".heic", ".tiff", ".tif"}


def main():
    print("Authenticating with Google (browser will open if needed)...")
    get_credentials()
    print("Authentication successful. token.json saved.\n")

    if not CONFIG_FILE.exists():
        print("config.json not found — please create it.")
        return

    config = json.loads(CONFIG_FILE.read_text())
    photos_dir = config.get("photos_dir", "")

    if not photos_dir or photos_dir.startswith("YOUR_"):
        print("Set 'photos_dir' in config.json to the folder containing your photos.")
        return

    folder = Path(photos_dir)
    if not folder.exists():
        print(f"photos_dir does not exist: {folder}")
        return

    files = [p for p in folder.rglob("*") if p.is_file() and p.suffix.lower() in SUPPORTED_EXTENSIONS]
    print(f"photos_dir: {folder}")
    print(f"Found {len(files)} supported image file(s).")

    if files:
        print("\nSample files:")
        for f in sorted(files)[:10]:
            print(f"  {f.relative_to(folder)}")
        if len(files) > 10:
            print(f"  ... and {len(files) - 10} more")


if __name__ == "__main__":
    main()
