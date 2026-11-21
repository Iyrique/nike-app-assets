"""Validate manifests, source credits, image files, dimensions, and duplicates."""

from __future__ import annotations

import logging
import re
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit

from PIL import Image

from common import EXPECTED_COUNTS, ROOT, SOURCES, hash_distance, perceptual_hash, read_json, sha256

LOG = logging.getLogger("validate_assets")
REQUIRED_SOURCE_FIELDS = ("id", "source", "sourcePage", "author", "license", "licenseUrl", "originalUrl", "downloadUrl", "category")
ALLOWED_LICENSES = {"CC0", "CC BY 2.0", "CC BY 3.0", "CC BY 4.0", "CC BY-SA 2.0", "CC BY-SA 3.0", "CC BY-SA 4.0"}
ALLOWED_TILES = {"small", "medium", "large"}
IMAGE_ROOT = ROOT / "images" / "personalization"


def validate() -> list[str]:
    errors: list[str] = []
    sources = read_json(SOURCES)
    manifest = read_json(ROOT / "manifests" / "personalization.json")
    if sources.get("version") != 1 or not isinstance(sources.get("images"), list):
        errors.append("Invalid source metadata schema")
    if manifest.get("version") != 1 or manifest.get("collection") != "personalization" or manifest.get("layout") != "mosaic":
        errors.append("Invalid Personalization manifest header")
    if not isinstance(manifest.get("images"), list):
        errors.append("Personalization images must be an array")
    source_rows = sources.get("images", []) if isinstance(sources.get("images"), list) else []
    image_rows = manifest.get("images", []) if isinstance(manifest.get("images"), list) else []
    source_ids: set[str] = set()
    source_urls: set[str] = set()
    source_categories: Counter[str] = Counter()
    for index, row in enumerate(source_rows):
        if not isinstance(row, dict):
            errors.append(f"Source record {index} is not an object")
            continue
        missing = [field for field in REQUIRED_SOURCE_FIELDS if not isinstance(row.get(field), str) or not row[field].strip()]
        if missing:
            errors.append(f"Source record {index} is missing {', '.join(missing)}")
            continue
        asset_id = row["id"]
        if asset_id in source_ids:
            errors.append(f"Duplicate metadata ID: {asset_id}")
        source_ids.add(asset_id)
        if row["originalUrl"] in source_urls:
            errors.append(f"Repeated original URL: {asset_id}")
        source_urls.add(row["originalUrl"])
        source_categories[row["category"]] += 1
        if row["category"] not in EXPECTED_COUNTS or not re.fullmatch(re.escape(row["category"]) + r"-\d{2}", asset_id):
            errors.append(f"ID/category mismatch: {asset_id}")
        if row["source"] != "Wikimedia Commons":
            errors.append(f"Unexpected source: {asset_id}")
        if row["license"] not in ALLOWED_LICENSES:
            errors.append(f"Unsupported license for {asset_id}: {row['license']}")
        for field, host in (("sourcePage", "commons.wikimedia.org"), ("originalUrl", "upload.wikimedia.org"), ("downloadUrl", "thumb.wikimedia.org"), ("licenseUrl", "creativecommons.org")):
            url = urlsplit(row[field])
            if url.scheme != "https" or url.hostname != host:
                errors.append(f"Invalid {field} for {asset_id}")
    if dict(source_categories) != EXPECTED_COUNTS:
        errors.append(f"Metadata category counts {dict(source_categories)} != {EXPECTED_COUNTS}")

    image_ids: set[str] = set()
    paths: set[Path] = set()
    category_counts: Counter[str] = Counter()
    exact: dict[str, str] = {}
    visual: dict[str, int] = {}
    for index, row in enumerate(image_rows):
        if not isinstance(row, dict):
            errors.append(f"Manifest row {index} is not an object")
            continue
        asset_id = row.get("id")
        if not isinstance(asset_id, str):
            errors.append(f"Manifest row {index} has no ID")
            continue
        if asset_id in image_ids:
            errors.append(f"Duplicate manifest ID: {asset_id}")
        image_ids.add(asset_id)
        category = row.get("category")
        category_counts[category] += 1
        if category not in EXPECTED_COUNTS or not asset_id.startswith(category + "-"):
            errors.append(f"Manifest category mismatch: {asset_id}")
        if row.get("tile") not in ALLOWED_TILES:
            errors.append(f"Invalid tile: {asset_id}")
        if row.get("position") != index:
            errors.append(f"Incorrect position for {asset_id}")
        path_value = row.get("path")
        if not isinstance(path_value, str) or Path(path_value).is_absolute():
            errors.append(f"Invalid relative path for {asset_id}")
            continue
        path = (ROOT / path_value).resolve()
        if not path.is_relative_to(IMAGE_ROOT.resolve()) or path.name != f"{asset_id}.webp":
            errors.append(f"Unsafe or unexpected path for {asset_id}: {path_value}")
            continue
        if path in paths:
            errors.append(f"Repeated image path: {path_value}")
        paths.add(path)
        if not path.is_file() or path.stat().st_size == 0:
            errors.append(f"Missing or empty image: {path_value}")
            continue
        try:
            with Image.open(path) as image:
                image.load()
                if image.format != "WEBP" or image.mode not in {"RGB", "RGBA"}:
                    errors.append(f"Unexpected image format/mode: {asset_id}")
                width, height = image.size
                if max(width, height) > 1200 or min(width, height) < 1:
                    errors.append(f"Invalid image size: {asset_id} {width}x{height}")
                if image.info.get("exif"):
                    errors.append(f"EXIF metadata remains: {asset_id}")
                actual_ratio = width / height
                declared_ratio = row.get("aspectRatio")
                if not isinstance(declared_ratio, (int, float)) or abs(actual_ratio - declared_ratio) > 0.00001:
                    errors.append(f"Incorrect aspectRatio for {asset_id}: {declared_ratio} vs {actual_ratio:.6f}")
                visual_hash = perceptual_hash(image)
            checksum = sha256(path)
            if checksum in exact:
                errors.append(f"Exact duplicate: {asset_id} and {exact[checksum]}")
            exact[checksum] = asset_id
            for other_id, other_hash in visual.items():
                if hash_distance(visual_hash, other_hash) <= 5:
                    errors.append(f"Near duplicate: {asset_id} and {other_id}")
            visual[asset_id] = visual_hash
        except (OSError, ValueError) as exc:
            errors.append(f"Cannot decode {asset_id}: {exc}")
    if image_ids != source_ids:
        errors.append(f"Metadata/manifest ID sets differ: missing metadata {sorted(image_ids - source_ids)}, missing images {sorted(source_ids - image_ids)}")
    if dict(category_counts) != EXPECTED_COUNTS:
        errors.append(f"Manifest category counts {dict(category_counts)} != {EXPECTED_COUNTS}")
    extra = set(IMAGE_ROOT.glob("*.webp")) - paths
    if extra:
        errors.append(f"Unreferenced WebP images: {', '.join(sorted(path.name for path in extra))}")
    for name in ("products", "collections"):
        document = read_json(ROOT / "manifests" / f"{name}.json")
        if document != {"version": 1, "collection": name, "items": []}:
            errors.append(f"Invalid empty {name} manifest")
    for path in ROOT.rglob("*"):
        if path.is_file() and path.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"} and ".cache" not in path.parts and path.stat().st_size == 0:
            errors.append(f"Empty image file: {path.relative_to(ROOT)}")
    return errors


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        errors = validate()
    except (OSError, ValueError, KeyError, TypeError) as exc:
        LOG.error("Validation could not complete: %s", exc)
        return 1
    if errors:
        for error in errors:
            LOG.error("%s", error)
        LOG.error("Validation failed with %d error(s)", len(errors))
        return 1
    LOG.info("Validation passed: 44 images, category counts %s", EXPECTED_COUNTS)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
