"""Download uncached Wikimedia Commons renditions for Interests Selection."""

from __future__ import annotations

import argparse
import hashlib
import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from collect_images import download
from common import INTEREST_SOURCES, ROOT, interest_image_path, read_json

LOG = logging.getLogger("collect_interests")
DOWNLOADS = ROOT / ".cache" / "interest_downloads"


def cache_dir(record: dict) -> Path:
    """Keep changed source URLs from reusing an earlier rendition for an ID."""
    digest = hashlib.sha256(record["downloadUrl"].encode("utf-8")).hexdigest()[:12]
    return DOWNLOADS / digest


def collect(record: dict) -> str:
    asset_id = record["id"]
    target = interest_image_path(asset_id)
    if target.is_file():
        LOG.info("Already processed: %s", asset_id)
        return "processed"
    reused = record.get("processing", {}).get("sourceAssetPath")
    if reused:
        source = (ROOT / reused).resolve()
        if not source.is_relative_to((ROOT / "images" / "personalization").resolve()) or not source.is_file():
            raise ValueError(f"Missing or unsafe Personalization source for {asset_id}: {reused}")
        LOG.info("Using local Personalization source: %s", asset_id)
        return "local"
    return download(record, processed_path=target, downloads=cache_dir(record))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=2, help="Concurrent downloads (default: 2)")
    args = parser.parse_args()
    if not 1 <= args.workers <= 6:
        parser.error("--workers must be between 1 and 6")
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    records = read_json(INTEREST_SOURCES)["images"]
    failures = []
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = {pool.submit(collect, record): record["id"] for record in records}
        for future in as_completed(futures):
            try:
                future.result()
            except Exception as exc:
                LOG.error("%s", exc)
                failures.append(futures[future])
    if failures:
        LOG.error("Failed interests: %s", ", ".join(sorted(failures)))
        return 1
    LOG.info("All %d Interests sources are available or already processed", len(records))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
