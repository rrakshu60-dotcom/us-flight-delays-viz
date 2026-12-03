"""
Generic Kaggle dataset downloader (no third-party dependencies).

    python scripts/kaggle_download.py --dataset owner/slug --file name.csv --out data/raw
    python scripts/kaggle_download.py --config config/settings.json      # reads the "source" block

Authentication (first match wins):
  1. KAGGLE_API_TOKEN env var            -> "Authorization: Bearer <token>"
  2. KAGGLE_USERNAME + KAGGLE_KEY env    -> HTTP basic auth
  3. ~/.kaggle/kaggle.json               -> HTTP basic auth
If none is set the request is sent unauthenticated (works behind a proxy that injects credentials).
Downloads are unzipped automatically when Kaggle returns a zip archive.
"""
from __future__ import annotations

import argparse
import base64
import io
import json
import os
import sys
import urllib.request
import zipfile
from pathlib import Path

API = "https://www.kaggle.com/api/v1/datasets/download"


def _auth_header() -> dict[str, str]:
    if os.environ.get("KAGGLE_API_TOKEN"):
        return {"Authorization": f"Bearer {os.environ['KAGGLE_API_TOKEN']}"}
    user, key = os.environ.get("KAGGLE_USERNAME"), os.environ.get("KAGGLE_KEY")
    cfg = Path.home() / ".kaggle" / "kaggle.json"
    if not (user and key) and cfg.exists():
        j = json.loads(cfg.read_text())
        user, key = j.get("username"), j.get("key")
    if user and key:
        return {"Authorization": "Basic " + base64.b64encode(f"{user}:{key}".encode()).decode()}
    return {}


def download(dataset: str, file: str | None, out: Path) -> list[Path]:
    out.mkdir(parents=True, exist_ok=True)
    url = f"{API}/{dataset}" + (f"/{urllib.request.quote(file)}" if file else "")
    req = urllib.request.Request(url, headers={"User-Agent": "portfolio-downloader", **_auth_header()})
    with urllib.request.urlopen(req, timeout=1800) as r:
        payload = r.read()
    if payload[:2] == b"PK":
        with zipfile.ZipFile(io.BytesIO(payload)) as z:
            z.extractall(out)
            written = [out / n for n in z.namelist() if not n.endswith("/")]
    else:
        target = out / (Path(file).name if file else dataset.split("/")[-1])
        target.write_bytes(payload)
        written = [target]
    for w in written:
        print(f"downloaded {w} ({w.stat().st_size:,} bytes)")
    return written


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", type=Path, help="settings.json with a 'source' block {kaggle_dataset, kaggle_files, raw_dir}")
    ap.add_argument("--dataset"); ap.add_argument("--file", action="append"); ap.add_argument("--out", type=Path)
    a = ap.parse_args()
    if a.config:
        s = json.loads(a.config.read_text())["source"]
        root = a.config.resolve().parents[1]
        dataset, files, out = s["kaggle_dataset"], s.get("kaggle_files") or [None], root / s["raw_dir"]
    elif a.dataset:
        dataset, files, out = a.dataset, a.file or [None], a.out or Path("data/raw")
    else:
        ap.error("give --config or --dataset")
    for f in files:
        download(dataset, f, out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
