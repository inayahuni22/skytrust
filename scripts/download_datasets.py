"""
Download labelled attack datasets into data/raw/.

Currently: the "ADS-B Message Injection Attacks Dataset"
  Ould Slimane, Benouadah, Kaabouch (University of North Dakota), Mendeley Data,
  V1, 2022. DOI 10.17632/6fhw732ccz.1  https://data.mendeley.com/datasets/6fhw732ccz/1
  Licence: CC BY 4.0 (free to use; must credit the authors).
  22,316 ADS-B messages (real ones from OpenSky + simulated injected ones), labelled:
    0 = legitimate, 1 = path modification, 2 = ghost aircraft, 3 = velocity drift

Download links come from Mendeley's public API listing for version 1
(https://data.mendeley.com/public-api/datasets/6fhw732ccz/files?folder_id=root&version=1).
Each file has a published SHA-256 hash; we check it so we know the file is
complete and unmodified. Files already present with the right hash are skipped.

Usage (from the project root, with the venv active):
    python scripts/download_datasets.py
"""

import hashlib
import sys
from pathlib import Path

import requests

DATA_DIR = Path(__file__).resolve().parent.parent / "data" / "raw"

MENDELEY_FILES = "https://data.mendeley.com/public-files/datasets/6fhw732ccz/files"

# Mendeley's firewall answers 403 to the default "python-requests" User-Agent,
# so we identify ourselves honestly instead.
HEADERS = {"User-Agent": "SkyTrust/0.1 (student research project)"}

# (folder, filename, download URL, expected sha256)
DATASETS = [
    (
        "adsb_injection",
        "Dataset.csv",
        f"{MENDELEY_FILES}/31c263fe-d30f-4c91-be66-ebe7821bffa9/file_downloaded",
        "bb6e1419103283cd7cea508433fe6bbaf9c66b6b155854a6ff08529392df21c3",
    ),
    (
        "adsb_injection",
        "Receiver messages.csv",   # supplementary raw messages from the receiver
        f"{MENDELEY_FILES}/622d79a2-304f-4927-bb91-b91c2628a148/file_downloaded",
        "96ecefdad7e8b06a39976270274921f256092ccc201582c487a7dd246daff977",
    ),
]

MANUAL_STEPS = """
Automatic download failed. To download manually:
  1. Open https://data.mendeley.com/datasets/6fhw732ccz/1 in a browser.
  2. Click "Download All" (or download Dataset.csv and Receiver messages.csv).
  3. Unzip if needed and put both CSV files in data/raw/adsb_injection/
"""


def sha256_of(path):
    """Return the SHA-256 hash of a file as a hex string."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def download(url, out_path):
    """Stream a URL to disk (writes to a .part file first, then renames)."""
    tmp = out_path.with_suffix(out_path.suffix + ".part")
    with requests.get(url, headers=HEADERS, stream=True, timeout=60) as resp:
        resp.raise_for_status()
        with open(tmp, "wb") as f:
            for chunk in resp.iter_content(1 << 16):
                f.write(chunk)
    tmp.replace(out_path)


def main():
    ok = True
    for folder, name, url, expected in DATASETS:
        out_dir = DATA_DIR / folder
        out_dir.mkdir(parents=True, exist_ok=True)
        out_path = out_dir / name

        if out_path.exists() and sha256_of(out_path) == expected:
            print(f"[skip] {out_path} already downloaded")
            continue

        print(f"[get ] {name} ...")
        try:
            download(url, out_path)
        except requests.RequestException as e:
            print(f"[fail] {name}: {e}")
            ok = False
            continue

        if sha256_of(out_path) != expected:
            print(f"[fail] {name}: hash mismatch (file incomplete or changed)")
            out_path.unlink()
            ok = False
            continue
        print(f"[ ok ] {out_path} ({out_path.stat().st_size:,} bytes, hash verified)")

    if not ok:
        print(MANUAL_STEPS)
        sys.exit(1)


if __name__ == "__main__":
    main()
