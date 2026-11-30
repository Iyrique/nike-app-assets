"""Crop Shop sources to 800×1000 cards or 1200×400 banners as WebP."""

from __future__ import annotations

import logging
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError

from collect_shop_assets import asset_id, cached_source
from common import ROOT, SHOP_SOURCES, hash_distance, perceptual_hash, read_json, sha256

LOG = logging.getLogger("process_shop")
QUALITY = 85


def source_path(record: dict) -> Path:
    reused = record["processing"].get("sourceAssetPath")
    if reused:
        source = (ROOT / reused).resolve()
        roots = [(ROOT / "images" / name).resolve() for name in ("personalization", "interests")]
        if not any(source.is_relative_to(root) for root in roots) or not source.is_file():
            raise ValueError(f"Missing or unsafe local source: {reused}")
        return source
    return cached_source(record)


def valid_target(path: Path, size: tuple[int, int]) -> bool:
    if not path.is_file() or path.stat().st_size == 0:
        return False
    try:
        with Image.open(path) as image:
            image.load()
            return (image.format == "WEBP" and image.mode == "RGB"
                    and image.size == size and not image.info.get("exif"))
    except (OSError, ValueError):
        return False


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    records = read_json(SHOP_SOURCES)["images"]
    fingerprints: dict[str, tuple[str, int]] = {}
    failures: list[str] = []
    for record in records:
        image_path = record.get("imagePath")
        if image_path is None:
            LOG.warning("No Shop image: %s", asset_id(record))
            continue
        key = asset_id(record)
        target = (ROOT / image_path).resolve()
        if not target.is_relative_to((ROOT / "images" / "shop").resolve()):
            failures.append(key)
            LOG.error("Unsafe Shop imagePath: %s", image_path)
            continue
        size = tuple(record["finalResolution"])
        if valid_target(target, size):
            with Image.open(target) as image:
                fingerprints[key] = (sha256(target), perceptual_hash(image))
            LOG.info("Already processed: %s", key)
            continue
        temporary = target.with_name(target.stem + ".tmp.webp")
        try:
            source = source_path(record)
            with Image.open(source) as check:
                check.verify()
            with Image.open(source) as original:
                upright = ImageOps.exif_transpose(original).convert("RGB")
                focus = record["processing"]["cropFocus"]
                if (not isinstance(focus, list) or len(focus) != 2
                        or any(type(value) not in {int, float} or not 0 <= value <= 1 for value in focus)):
                    raise ValueError("Invalid cropFocus")
                final = ImageOps.fit(upright, size, method=Image.Resampling.LANCZOS,
                                     centering=tuple(focus))
                target.parent.mkdir(parents=True, exist_ok=True)
                final.save(temporary, format="WEBP", quality=QUALITY, method=6)
            if not valid_target(temporary, size):
                raise ValueError("Invalid encoded WebP")
            with Image.open(temporary) as check:
                visual_hash = perceptual_hash(check)
            checksum = sha256(temporary)
            for other_id, (other_checksum, other_hash) in fingerprints.items():
                if checksum == other_checksum or hash_distance(visual_hash, other_hash) <= 5:
                    raise ValueError(f"Duplicate or near duplicate of {other_id}")
            temporary.replace(target)
            fingerprints[key] = (checksum, visual_hash)
            LOG.info("Processed %s (%d bytes)", key, target.stat().st_size)
        except (OSError, ValueError, UnidentifiedImageError) as exc:
            temporary.unlink(missing_ok=True)
            failures.append(key)
            LOG.error("Could not process %s: %s", key, exc)
    if failures:
        LOG.error("Failed Shop images: %s", ", ".join(failures))
        return 1
    LOG.info("All %d Shop images are processed", sum(r.get("imagePath") is not None for r in records))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
