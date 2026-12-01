"""Validate manifests, source credits, image files, dimensions, and duplicates."""

from __future__ import annotations

import logging
import re
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit

from PIL import Image

from common import (
    EXPECTED_COUNTS, INTEREST_CATEGORIES, INTEREST_SOURCES, ROOT, SOURCES,
    hash_distance, perceptual_hash, read_json, sha256,
)
from validate_shop import validate_shop
from validate_catalogs import validate_catalogs

LOG = logging.getLogger("validate_assets")
REQUIRED_SOURCE_FIELDS = ("id", "source", "sourcePage", "author", "license", "licenseUrl", "originalUrl", "downloadUrl", "category")
ALLOWED_LICENSES = {"CC0", "CC BY 2.0", "CC BY 3.0", "CC BY 4.0", "CC BY-SA 2.0", "CC BY-SA 3.0", "CC BY-SA 4.0"}
ALLOWED_TILES = {"small", "medium", "large"}
IMAGE_ROOT = ROOT / "images" / "personalization"
INTEREST_IMAGE_ROOT = ROOT / "images" / "interests"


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


def validate_interests() -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    manifest = read_json(ROOT / "manifests" / "interests.json")
    metadata = read_json(INTEREST_SOURCES)
    expected = dict(INTEREST_CATEGORIES)
    if manifest.get("version") != 1 or manifest.get("collection") != "interests":
        errors.append("Invalid Interests manifest header")
    if metadata.get("version") != 1 or metadata.get("collection") != "interests":
        errors.append("Invalid Interests metadata header")
    rows = manifest.get("categories")
    sources = metadata.get("images")
    if not isinstance(rows, list):
        errors.append("Interests categories must be an array")
        rows = []
    if not isinstance(sources, list):
        errors.append("Interests metadata images must be an array")
        sources = []
    if len(rows) != len(expected):
        errors.append(f"Expected {len(expected)} Interests categories, found {len(rows)}")

    source_by_id: dict[str, dict] = {}
    source_urls: set[str] = set()
    for index, row in enumerate(sources):
        if not isinstance(row, dict):
            errors.append(f"Interests metadata row {index} is not an object")
            continue
        asset_id = row.get("id")
        if not isinstance(asset_id, str) or asset_id not in expected:
            errors.append(f"Unknown Interests metadata ID at row {index}: {asset_id}")
            continue
        if asset_id in source_by_id:
            errors.append(f"Duplicate Interests metadata ID: {asset_id}")
        source_by_id[asset_id] = row
        if row.get("name") != expected[asset_id]:
            errors.append(f"Incorrect Interests metadata name: {asset_id}")
        if row.get("imagePath") != f"images/interests/{asset_id}.webp":
            errors.append(f"Incorrect Interests metadata imagePath: {asset_id}")
        for field in ("source", "sourcePage", "originalUrl", "downloadUrl", "author", "license", "licenseUrl", "representationNote"):
            if not isinstance(row.get(field), str) or not row[field].strip():
                errors.append(f"Missing Interests metadata {field}: {asset_id}")
        if row.get("source") != "Wikimedia Commons":
            errors.append(f"Unexpected Interests source: {asset_id}")
        if row.get("license") not in ALLOWED_LICENSES:
            errors.append(f"Unsupported Interests license: {asset_id}")
        if row.get("representation") not in {"exact", "neutral"}:
            errors.append(f"Invalid Interests representation: {asset_id}")
        for field, hosts in (
            ("sourcePage", {"commons.wikimedia.org"}),
            ("originalUrl", {"upload.wikimedia.org"}),
            ("downloadUrl", {"upload.wikimedia.org", "thumb.wikimedia.org"}),
            ("licenseUrl", {"creativecommons.org"}),
        ):
            value = row.get(field)
            url = urlsplit(value if isinstance(value, str) else "")
            if url.scheme != "https" or url.hostname not in hosts:
                errors.append(f"Invalid Interests {field}: {asset_id}")
        original = row.get("originalUrl")
        if isinstance(original, str):
            if original in source_urls:
                errors.append(f"Repeated Interests original URL: {asset_id}")
            source_urls.add(original)
        processing = row.get("processing")
        if not isinstance(processing, dict):
            errors.append(f"Missing Interests processing metadata: {asset_id}")
            continue
        focus = processing.get("cropFocus")
        fraction = processing.get("cropFraction")
        if not isinstance(focus, list) or len(focus) != 2 or any(type(value) not in {int, float} or not 0 <= value <= 1 for value in focus):
            errors.append(f"Invalid Interests cropFocus: {asset_id}")
        if type(fraction) not in {int, float} or not 0 < fraction <= 1:
            errors.append(f"Invalid Interests cropFraction: {asset_id}")
        for field, value in (
            ("orientationCorrected", True), ("colorMode", "RGB"), ("crop", "square"),
            ("size", [512, 512]), ("format", "WebP"), ("quality", 85), ("exifRemoved", True),
        ):
            if processing.get(field) != value:
                errors.append(f"Invalid Interests processing {field}: {asset_id}")
        reused = processing.get("sourceAssetPath")
        if reused is not None:
            if not isinstance(reused, str) or Path(reused).is_absolute():
                errors.append(f"Unsafe Interests sourceAssetPath: {asset_id}")
            else:
                local = (ROOT / reused).resolve()
                if not local.is_relative_to(IMAGE_ROOT.resolve()) or not local.is_file():
                    errors.append(f"Missing or unsafe Interests sourceAssetPath: {asset_id}")

    ids: set[str] = set()
    positions: set[int] = set()
    paths: set[Path] = set()
    exact: dict[str, str] = {}
    visual: dict[str, int] = {}
    names: list[str] = []
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            errors.append(f"Interests category row {index} is not an object")
            continue
        asset_id = row.get("id")
        name = row.get("name")
        if not isinstance(asset_id, str) or asset_id not in expected:
            errors.append(f"Unknown Interests ID at row {index}: {asset_id}")
            continue
        if asset_id in ids:
            errors.append(f"Duplicate Interests ID: {asset_id}")
        ids.add(asset_id)
        if name != expected[asset_id]:
            errors.append(f"Incorrect Interests name: {asset_id}")
        if isinstance(name, str):
            names.append(name)
        position = row.get("position")
        if type(position) is not int or position != index:
            errors.append(f"Incorrect Interests position: {asset_id}")
        if type(position) is int:
            if position in positions:
                errors.append(f"Duplicate Interests position: {position}")
            positions.add(position)
        path_value = row.get("imagePath")
        if path_value is None:
            warnings.append(f"Missing Interests image: {asset_id}")
            if asset_id in source_by_id:
                errors.append(f"Interests metadata exists but imagePath is null: {asset_id}")
            continue
        if not isinstance(path_value, str) or Path(path_value).is_absolute():
            errors.append(f"Invalid Interests imagePath: {asset_id}")
            continue
        path = (ROOT / path_value).resolve()
        if not path.is_relative_to(INTEREST_IMAGE_ROOT.resolve()) or path.name != f"{asset_id}.webp":
            errors.append(f"Unsafe or unexpected Interests imagePath: {asset_id}")
            continue
        if path in paths:
            errors.append(f"Repeated Interests imagePath: {asset_id}")
        paths.add(path)
        if asset_id not in source_by_id:
            errors.append(f"Missing Interests source metadata: {asset_id}")
        elif source_by_id[asset_id].get("imagePath") != path_value:
            errors.append(f"Interests metadata/manifest path mismatch: {asset_id}")
        if not path.is_file() or path.stat().st_size == 0:
            errors.append(f"Missing or empty Interests image: {asset_id}")
            continue
        try:
            with Image.open(path) as image:
                image.load()
                if image.format != "WEBP" or image.mode != "RGB" or image.size != (512, 512):
                    errors.append(f"Invalid Interests WebP format, mode or size: {asset_id}")
                if image.info.get("exif"):
                    errors.append(f"EXIF remains in Interests image: {asset_id}")
                visual_hash = perceptual_hash(image)
            checksum = sha256(path)
            if checksum in exact:
                errors.append(f"Exact duplicate Interests image: {asset_id} and {exact[checksum]}")
            exact[checksum] = asset_id
            for other_id, other_hash in visual.items():
                if hash_distance(visual_hash, other_hash) <= 5:
                    errors.append(f"Near duplicate Interests image: {asset_id} and {other_id}")
            visual[asset_id] = visual_hash
        except (OSError, ValueError) as exc:
            errors.append(f"Cannot decode Interests image {asset_id}: {exc}")
    if ids != set(expected):
        errors.append(f"Incorrect Interests ID set: missing {sorted(set(expected) - ids)}, extra {sorted(ids - set(expected))}")
    if names != sorted(names, key=str.casefold):
        errors.append("Interests categories are not alphabetized by name")
    if set(source_by_id) != {row.get("id") for row in rows if isinstance(row, dict) and row.get("imagePath") is not None}:
        errors.append("Interests metadata and imaged category ID sets differ")
    extra = set(INTEREST_IMAGE_ROOT.glob("*.webp")) - paths
    if extra:
        errors.append(f"Unreferenced Interests WebP images: {', '.join(sorted(path.name for path in extra))}")
    return errors, warnings


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        errors = validate()
        interest_errors, warnings = validate_interests()
        errors.extend(interest_errors)
        shop_errors, shop_warnings, shop_counts = validate_shop()
        errors.extend(shop_errors)
        warnings.extend(shop_warnings)
        catalog_errors, catalog_counts = validate_catalogs()
        errors.extend(catalog_errors)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        LOG.error("Validation could not complete: %s", exc)
        return 1
    for warning in warnings:
        LOG.warning("%s", warning)
    if errors:
        for error in errors:
            LOG.error("%s", error)
        LOG.error("Validation failed with %d error(s)", len(errors))
        return 1
    LOG.info(
        "Validation passed: 44 Personalization images, 18 Interests images, "
        "%d Shop categories, %d sections, %d cards, %d banners (%d images), "
        "%d product catalogs with %d entries (%d unique products, %d images), "
        "detail manifests: %d; gallery images: %d",
        shop_counts["categories"], shop_counts["sections"], shop_counts["cards"],
        shop_counts["banners"], shop_counts["images"],
        catalog_counts["catalogs"], catalog_counts["products"],
        catalog_counts["uniqueProducts"], catalog_counts["images"],
        catalog_counts["details"], catalog_counts["detailImages"],
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
