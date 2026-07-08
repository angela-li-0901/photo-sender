# Photo Sender

Emails one random geotagged photo from a local folder every day, with a subject line like:

> Day 53 - San José del Cabo, B.C.S., MX - 3 September 2021

It keeps a running day streak, never repeats a photo until the whole album has been sent, reads the location from the photo's GPS EXIF data (or a Google Photos Takeout sidecar JSON), and reverse-geocodes it into a human-readable place name.

## How it works

1. Picks a random photo from `photos_dir` that hasn't been sent yet (`photos.py`)
2. Extracts GPS coordinates from EXIF or a Takeout sidecar `.json` (`geocoding.py`)
3. Reverse-geocodes the coordinates via the Google Maps API (`geocoding.py`)
4. Sends the photo as an email attachment via the Gmail API (`email_sender.py`)
5. Updates the streak and sent-photo list in `state.json` (`streak.py`)

HEIC photos are converted to JPEG before sending. If every photo has been sent, the cycle resets and starts over.

## Setup

### 1. Install dependencies

```
pip install -r requirements.txt
```

### 2. Google Cloud credentials

You need a Google Cloud project with:

- **Gmail API** enabled, plus OAuth 2.0 Desktop credentials — download the client secret file and save it as `credentials.json` in this folder
- **Geocoding API** enabled (requires billing), plus an API key for `maps_api_key`

### 3. Configuration

Copy the template and fill in your values:

```
cp config.example.json config.json
```

| Key | Description |
| --- | --- |
| `photos_dir` | Folder to pull photos from (searched recursively) |
| `recipient_email` | One address or a list of addresses |
| `sender_email` | The Gmail account that sends the email |
| `maps_api_key` | Google Maps Geocoding API key |
| `max_retries` | How many photos to try before giving up finding one with GPS |
| `log_level` | Python logging level (default `INFO`) |

### 4. First run

```
python setup.py
```

This opens a browser for Google sign-in (saves `token.json`) and verifies your photos directory.

## Usage

```
python photo_sender.py            # normal run (no-op if already ran today)
python photo_sender.py --dry-run  # everything except sending and saving state
python photo_sender.py --force    # bypass the already-ran-today check
```

## Scheduling (Windows)

Create a daily task in Task Scheduler pointing at your Python interpreter:

- **Program**: `C:\Python313\python.exe` (or your path)
- **Arguments**: `photo_sender.py`
- **Start in**: the folder containing this project

The script is idempotent per day, so a retry trigger is safe.

## Files that stay local

`config.json`, `credentials.json`, `token.json`, `state.json`, and logs are gitignored — they contain secrets or personal state and should never be committed.
