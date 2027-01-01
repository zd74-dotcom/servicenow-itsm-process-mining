"""Download the ServiceNow Incident Management Enriched Event Log dataset.

Canonical source:
  UCI Machine Learning Repository #498
  (identical data to Kaggle: mexwell/incident-event-log-dataset)
  ~141,712 event rows, ~24,918 unique incidents, 36 columns.
"""
import io
import os
import sys
import zipfile
from pathlib import Path

import requests

UCI_ZIP_URL = (
    "https://archive.ics.uci.edu/static/public/498/"
    "incident+management+process+enriched+event+log.zip"
)
PROJECT_ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = PROJECT_ROOT / "data" / "raw"
TARGET_CSV = RAW_DIR / "incident_event_log.csv"


def download_dataset(force: bool = False) -> Path:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    if TARGET_CSV.exists() and not force and TARGET_CSV.stat().st_size > 1_000_000:
        size_mb = TARGET_CSV.stat().st_size / (1024 * 1024)
        print(f"[skip] Dataset already exists: {TARGET_CSV} ({size_mb:.2f} MB)")
        return TARGET_CSV

    print(f"[download] Fetching {UCI_ZIP_URL} ...")
    resp = requests.get(UCI_ZIP_URL, timeout=120)
    resp.raise_for_status()

    print(f"[extract] Downloaded {len(resp.content) / (1024 * 1024):.2f} MB. Extracting ...")
    with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
        csv_members = [m for m in zf.namelist() if m.lower().endswith(".csv")]
        if not csv_members:
            raise RuntimeError(f"No CSV found in zip archive. Contents: {zf.namelist()}")
        member = csv_members[0]
        print(f"[extract] Extracting {member} -> {TARGET_CSV}")
        with zf.open(member) as src, open(TARGET_CSV, "wb") as dst:
            dst.write(src.read())

    size_mb = TARGET_CSV.stat().st_size / (1024 * 1024)
    print(f"[done] Saved {TARGET_CSV} ({size_mb:.2f} MB)")
    return TARGET_CSV


if __name__ == "__main__":
    force_flag = "--force" in sys.argv
    download_dataset(force=force_flag)
