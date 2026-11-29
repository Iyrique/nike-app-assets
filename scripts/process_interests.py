"""Crop Interests photographs around their subjects and encode 512 px WebP."""

from __future__ import annotations

import logging
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError

from collect_interests import cache_dir
from common import (
    INTEREST_SOURCES, ROOT, hash_distance, interest_image_path,
    perceptual_hash, read_json, sha256,
)

LOG = logging.getLogger("process_interests")
SIZE = 512
QUALITY = 85


def source_path(record: dict) -> Path:
    reused = record["processing"].get("sourceAssetPath")
    if reused:
        path = (ROOT / reused).resolve()
        if not path.is_relative_to((ROOT / "images" / "personalization").resolve()):
            raise ValueError(f"Unsafe local source: {reused}")
        return path
    matches = [path for path in cache_dir(record).glob(f"{record['id']}.*") if path.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}]
    if len(matches) != 1:
        raise ValueError(f"Expected one cached source for {record['id']}, found {len(matches)}")
    return matches[0]


def crop_square(image: Image.Image, focus: list[float], fraction: float) -> Image.Image:
    width, height = image.size
    if not (0 < fraction <= 1) or len(focus) != 2 or any(not 0 <= value <= 1 for value in focus):
        raise ValueError("Invalid crop parameters")
    side = max(1, round(min(width, height) * fraction))
    left = min(max(round(width * focus[0] - side / 2), 0), width - side)
    top = min(max(round(height * focus[1] - side / 2), 0), height - side)
    return image.crop((left, top, left + side, top + side))


def valid_target(path: Path) -> bool:
    if not path.is_file() or path.stat().st_size == 0:
        return False
    try:
        with Image.open(path) as image:
            image.load()
            return image.format == "WEBP" and image.mode == "RGB" and image.size == (SIZE, SIZE) and not image.info.get("exif")
    except (OSError, ValueError):
        return False


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    records = read_json(INTEREST_SOURCES)["images"]
    fingerprints: dict[str, tuple[str, int]] = {}
    for record in records:
        target = interest_image_path(record["id"])
        if valid_target(target):
            with Image.open(target) as image:
                fingerprints[record["id"]] = (sha256(target), perceptual_hash(image))

    failures = []
    for record in records:
        asset_id = record["id"]
        target = interest_image_path(asset_id)
        if asset_id in fingerprints:
            LOG.info("Already processed: %s", asset_id)
            continue
        temporary = target.with_name(target.stem + ".tmp.webp")
        try:
            source = source_path(record)
            with Image.open(source) as check:
                check.verify()
            with Image.open(source) as original:
                upright = ImageOps.exif_transpose(original).convert("RGB")
                processing = record["processing"]
                square = crop_square(upright, processing["cropFocus"], processing["cropFraction"])
                final = square.resize((SIZE, SIZE), Image.Resampling.LANCZOS)
                target.parent.mkdir(parents=True, exist_ok=True)
                final.save(temporary, format="WEBP", quality=QUALITY, method=6)
            if not valid_target(temporary):
                raise ValueError("Invalid encoded WebP")
            with Image.open(temporary) as check:
                visual_hash = perceptual_hash(check)
            checksum = sha256(temporary)
            for other_id, (other_checksum, other_hash) in fingerprints.items():
                if checksum == other_checksum or hash_distance(visual_hash, other_hash) <= 5:
                    raise ValueError(f"Duplicate or near duplicate of {other_id}")
            temporary.replace(target)
            fingerprints[asset_id] = (checksum, visual_hash)
            LOG.info("Processed %s (%d bytes)", asset_id, target.stat().st_size)
        except (OSError, ValueError, UnidentifiedImageError) as exc:
            temporary.unlink(missing_ok=True)
            failures.append(asset_id)
            LOG.error("Could not process %s: %s", asset_id, exc)
    if failures:
        LOG.error("Failed images: %s", ", ".join(failures))
        return 1
    LOG.info("All %d Interests images are processed", len(records))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
