"""Normalize originals and encode the Personalization assets as 1200 px WebP."""

from __future__ import annotations

import logging
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError

from collect_images import DOWNLOADS
from common import SOURCES, hash_distance, image_path, perceptual_hash, read_json, sha256

LOG = logging.getLogger("process_images")
MAX_SIDE = 1200
WEBP_QUALITY = 82
NEAR_DUPLICATE_DISTANCE = 5


def source_path(asset_id: str) -> Path:
    matches = [path for path in DOWNLOADS.glob(f"{asset_id}.*") if path.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}]
    if len(matches) != 1:
        raise ValueError(f"Expected one cached source rendition for {asset_id}, found {len(matches)}")
    return matches[0]


def fingerprint(path: Path) -> tuple[str, int]:
    with Image.open(path) as image:
        return sha256(path), perceptual_hash(image)


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    records = read_json(SOURCES)["images"]
    existing: dict[str, tuple[str, int]] = {}
    for record in records:
        path = image_path(record["id"])
        if path.is_file():
            existing[record["id"]] = fingerprint(path)
    failures = []
    for record in records:
        asset_id = record["id"]
        target = image_path(asset_id)
        if target.is_file():
            LOG.info("Already processed: %s", asset_id)
            continue
        temporary = target.with_name(target.stem + ".tmp.webp")
        try:
            downloaded = source_path(asset_id)
            with Image.open(downloaded) as check:
                check.verify()
            with Image.open(downloaded) as source:
                image = ImageOps.exif_transpose(source)
                image = image.convert("RGBA" if "A" in image.getbands() else "RGB")
                image.thumbnail((MAX_SIDE, MAX_SIDE), Image.Resampling.LANCZOS)
                target.parent.mkdir(parents=True, exist_ok=True)
                image.save(temporary, format="WEBP", quality=WEBP_QUALITY, method=6)
            with Image.open(temporary) as check:
                check.verify()
            checksum, visual_hash = fingerprint(temporary)
            for other_id, (other_checksum, other_hash) in existing.items():
                if checksum == other_checksum or hash_distance(visual_hash, other_hash) <= NEAR_DUPLICATE_DISTANCE:
                    raise ValueError(f"Duplicate or near duplicate of {other_id}")
            temporary.replace(target)
            existing[asset_id] = checksum, visual_hash
            LOG.info("Processed %s (%dx%d, %d bytes)", asset_id, image.width, image.height, target.stat().st_size)
        except (OSError, ValueError, UnidentifiedImageError) as exc:
            temporary.unlink(missing_ok=True)
            failures.append(asset_id)
            LOG.error("Could not process %s: %s", asset_id, exc)
    if failures:
        LOG.error("Failed images: %s", ", ".join(failures))
        return 1
    LOG.info("All %d images are processed", len(records))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
