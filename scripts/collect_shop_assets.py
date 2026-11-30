"""Download only missing Shop source renditions from Wikimedia Commons.

Existing Personalization/Interests photographs can be reused locally. New
sources are cached by URL, so changing a source does not silently reuse an old
download for the same Shop item.
"""

from __future__ import annotations

import argparse
import hashlib
import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from collect_images import download
from common import ROOT, SHOP_SOURCES, read_json

LOG = logging.getLogger("collect_shop_assets")
DOWNLOADS = ROOT / ".cache" / "shop_downloads"


def asset_id(record: dict) -> str:
    return f"{record['categoryId']}-{record['sectionId']}-{record['itemId']}"


def cache_dir(record: dict) -> Path:
    digest = hashlib.sha256(record["downloadUrl"].encode("utf-8")).hexdigest()[:12]
    return DOWNLOADS / digest


def cached_source(record: dict) -> Path:
    folder = cache_dir(record)
    matches = [path for path in folder.glob(f"{asset_id(record)}.*")
               if path.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}]
    if len(matches) != 1:
        raise ValueError(f"Expected one cached source for {asset_id(record)}, found {len(matches)}")
    return matches[0]


def collect(record: dict) -> str:
    image_path = record.get("imagePath")
    if image_path is None:
        LOG.warning("No licensed image selected: %s", asset_id(record))
        return "missing"
    target = (ROOT / image_path).resolve()
    if not target.is_relative_to((ROOT / "images" / "shop").resolve()):
        raise ValueError(f"Unsafe Shop imagePath: {image_path}")
    from process_shop import valid_target  # Local import avoids a module cycle.
    if valid_target(target, tuple(record["finalResolution"])):
        return "processed"
    reused = record["processing"].get("sourceAssetPath")
    if reused:
        source = (ROOT / reused).resolve()
        roots = [(ROOT / "images" / name).resolve() for name in ("personalization", "interests")]
        if not any(source.is_relative_to(root) for root in roots) or not source.is_file():
            raise ValueError(f"Missing or unsafe local source: {reused}")
        return "local"
    source_record = {"id": asset_id(record), "downloadUrl": record["downloadUrl"]}
    # download() skips existing processed paths. Supply a nonexistent sentinel
    # when the target exists but is invalid, allowing it to be regenerated.
    return download(source_record, processed_path=DOWNLOADS / "_needs_processing",
                    downloads=cache_dir(record))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=2, help="Concurrent downloads (default: 2)")
    args = parser.parse_args()
    if not 1 <= args.workers <= 2:
        parser.error("--workers must be 1 or 2 to keep Commons requests modest")
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    records = read_json(SHOP_SOURCES)["images"]
    failures: list[str] = []
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = {pool.submit(collect, row): asset_id(row) for row in records}
        for future in as_completed(futures):
            try:
                result = future.result()
                LOG.info("%s: %s", futures[future], result)
            except Exception as exc:
                LOG.error("%s: %s", futures[future], exc)
                failures.append(futures[future])
    if failures:
        LOG.error("Failed Shop sources: %s", ", ".join(sorted(failures)))
        return 1
    LOG.info("All %d Shop source records are available or already processed", len(records))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
