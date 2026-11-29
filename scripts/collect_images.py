"""Download the licensed Wikimedia Commons source renditions in image_sources.json."""

from __future__ import annotations

import argparse
import logging
import os
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from common import ROOT, SOURCES, image_path, read_json

LOG = logging.getLogger("collect_images")
DOWNLOADS = ROOT / ".cache" / "downloads"
MAX_BYTES = 30 * 1024 * 1024
TIMEOUT_SECONDS = 45
RETRIES = 3
USER_AGENT = os.environ.get(
    "NIKE_ASSETS_USER_AGENT",
    "NikeAppAssetsEducational/1.0 (UIKit asset repository; contact via repository issues)",
)


def download_path(record: dict[str, str], downloads: Path = DOWNLOADS) -> Path:
    suffix = Path(urlsplit(record["downloadUrl"]).path).suffix.lower()
    if suffix not in {".jpg", ".jpeg", ".png", ".webp"}:
        raise ValueError(f"Unsupported source extension for {record['id']}: {suffix}")
    return downloads / f"{record['id']}{suffix}"


def download(
    record: dict[str, str],
    processed_path: Path | None = None,
    downloads: Path = DOWNLOADS,
) -> str:
    asset_id = record["id"]
    if (processed_path or image_path(asset_id)).is_file():
        LOG.info("Already processed: %s", asset_id)
        return "processed"
    destination = download_path(record, downloads)
    if destination.is_file() and destination.stat().st_size:
        LOG.info("Source rendition cached: %s", asset_id)
        return "cached"
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(destination.name + ".part")
    for attempt in range(1, RETRIES + 1):
        try:
            request = Request(record["downloadUrl"], headers={"User-Agent": USER_AGENT})
            total = 0
            with urlopen(request, timeout=TIMEOUT_SECONDS) as response, temporary.open("wb") as output:
                while chunk := response.read(1024 * 1024):
                    total += len(chunk)
                    if total > MAX_BYTES:
                        raise ValueError(f"Source exceeds {MAX_BYTES} bytes")
                    output.write(chunk)
            if total == 0:
                raise ValueError("Empty HTTP response")
            temporary.replace(destination)
            LOG.info("Downloaded %s (%.1f MB)", asset_id, total / 1_000_000)
            return "downloaded"
        except (HTTPError, URLError, TimeoutError, OSError, ValueError) as exc:
            temporary.unlink(missing_ok=True)
            if attempt == RETRIES:
                raise RuntimeError(f"Unable to download {asset_id}: {exc}") from exc
            LOG.warning("Retry %s/%s for %s: %s", attempt, RETRIES, asset_id, exc)
            time.sleep(2 ** attempt)
    raise AssertionError("Unreachable retry state")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=2, help="Concurrent downloads (default: 2)")
    args = parser.parse_args()
    if not 1 <= args.workers <= 6:
        parser.error("--workers must be between 1 and 6")
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    records = read_json(SOURCES)["images"]
    failures = []
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = {pool.submit(download, record): record["id"] for record in records}
        for future in as_completed(futures):
            try:
                future.result()
            except Exception as exc:
                LOG.error("%s", exc)
                failures.append(futures[future])
    if failures:
        LOG.error("Failed downloads: %s", ", ".join(sorted(failures)))
        return 1
    LOG.info("All %d source renditions are available or already processed", len(records))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
