"""Validate the dynamic Shop catalog, photographs, and source credits."""

from __future__ import annotations

import re
from copy import deepcopy
from pathlib import Path
from urllib.parse import urlsplit

from PIL import Image

from common import (
    INTEREST_SOURCES, ROOT, SHOP_SOURCES, SOURCES, hash_distance,
    perceptual_hash, read_json, sha256,
)

IMAGE_ROOT = (ROOT / "images" / "shop").resolve()
KEBAB = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*\Z")
SECTION_TYPES = {"carousel": (800, 1000), "banners": (1200, 400)}
REQUIRED = {
    "men": {
        "featured": ("Best Sellers", "Featured in Nike Air", "Running Essentials",
                     "Training Essentials", "Everyday Style"),
        "collections": ("New & Featured", "Shoes", "Clothing", "Accessories & Equipment",
                        "Running", "Basketball", "Training & Gym", "Football", "Sale"),
    },
    "women": {
        "featured": ("Best Sellers", "Featured in Nike Air", "Running Essentials",
                     "Training Essentials", "Everyday Style"),
        "collections": ("New & Featured", "Shoes", "Clothing", "Accessories & Equipment",
                        "Running", "Yoga", "Training & Gym", "Lifestyle", "Sale"),
    },
    "kids": {
        "featured": ("Best Sellers", "Featured in Nike Air", "Everyday Essentials",
                     "Play & Sport", "Back to School"),
        "collections": ("New & Featured", "Shoes", "Clothing", "Accessories & Equipment",
                        "Older Kids", "Younger Kids", "Babies & Toddlers", "Sport & Play", "Sale"),
    },
}
REQUIRED_NAMES = {"men": "Men", "women": "Women", "kids": "Kids"}
REQUIRED_SECTION_TYPES = {"featured": "carousel", "collections": "banners"}
LICENSES = {
    "CC0": "https://creativecommons.org/publicdomain/zero/1.0",
    **{f"CC BY {version}": f"https://creativecommons.org/licenses/by/{version}"
       for version in ("2.0", "3.0", "4.0")},
    **{f"CC BY-SA {version}": f"https://creativecommons.org/licenses/by-sa/{version}"
       for version in ("2.0", "3.0", "4.0")},
}


def _id(value: object, context: str, errors: list[str]) -> str | None:
    if not isinstance(value, str) or not KEBAB.fullmatch(value):
        errors.append(f"Invalid kebab-case ID: {context}: {value!r}")
        return None
    return value


def _url(value: object, hosts: set[str], context: str, errors: list[str]) -> None:
    parsed = urlsplit(value if isinstance(value, str) else "")
    if parsed.scheme != "https" or parsed.hostname not in hosts:
        errors.append(f"Invalid {context} URL: {value!r}")


def _resolution(value: object, context: str, errors: list[str]) -> None:
    if (not isinstance(value, list) or len(value) != 2
            or any(type(number) is not int or number < 1 for number in value)):
        errors.append(f"Invalid {context}: {value!r}")


def _safe_path(value: object, category_id: str, item_id: str,
               errors: list[str]) -> Path | None:
    if not isinstance(value, str) or not value or Path(value).is_absolute():
        errors.append(f"Invalid Shop imagePath: {category_id}/{item_id}: {value!r}")
        return None
    path = (ROOT / value).resolve()
    if (not path.is_relative_to(IMAGE_ROOT / category_id) or path.suffix != ".webp"
            or path.name != f"{item_id}.webp"):
        errors.append(f"Unsafe or unexpected Shop imagePath: {category_id}/{item_id}: {value}")
        return None
    return path


def _metadata(record: dict, key: tuple[str, str, str], section_type: str,
              errors: list[str]) -> None:
    label = "/".join(key)
    for field in ("title", "source", "sourcePage", "originalUrl", "downloadUrl",
                  "author", "license", "licenseUrl", "representationNote"):
        if not isinstance(record.get(field), str) or not record[field].strip():
            errors.append(f"Missing Shop source {field}: {label}")
    if record.get("source") != "Wikimedia Commons":
        errors.append(f"Unsupported Shop source: {label}")
    _url(record.get("sourcePage"), {"commons.wikimedia.org"}, f"Shop sourcePage {label}", errors)
    if not str(record.get("sourcePage", "")).startswith("https://commons.wikimedia.org/wiki/File:"):
        errors.append(f"Shop sourcePage is not a Commons file: {label}")
    _url(record.get("originalUrl"), {"upload.wikimedia.org"}, f"Shop originalUrl {label}", errors)
    _url(record.get("downloadUrl"), {"upload.wikimedia.org", "thumb.wikimedia.org"},
         f"Shop downloadUrl {label}", errors)
    license_name = record.get("license")
    if license_name not in LICENSES:
        errors.append(f"Unsupported Shop license: {label}: {license_name}")
    elif str(record.get("licenseUrl", "")).rstrip("/") != LICENSES[license_name]:
        errors.append(f"Incorrect Shop license URL: {label}")
    if record.get("representation") not in {"exact", "neutral"}:
        errors.append(f"Invalid Shop representation: {label}")
    for field in ("originalResolution", "inputResolution", "finalResolution"):
        _resolution(record.get(field), f"Shop {field} {label}", errors)
    expected_size = SECTION_TYPES[section_type]
    if record.get("finalResolution") != list(expected_size):
        errors.append(f"Incorrect Shop finalResolution: {label}")
    processing = record.get("processing")
    if not isinstance(processing, dict):
        errors.append(f"Missing Shop processing metadata: {label}")
        return
    focus = processing.get("cropFocus")
    if (not isinstance(focus, list) or len(focus) != 2
            or any(type(value) not in {int, float} or not 0 <= value <= 1 for value in focus)):
        errors.append(f"Invalid Shop cropFocus: {label}")
    for field, expected in (
        ("orientationCorrected", True), ("colorMode", "RGB"), ("crop", "cover"),
        ("size", list(expected_size)), ("format", "WebP"), ("quality", 85),
        ("exifRemoved", True),
    ):
        if processing.get(field) != expected:
            errors.append(f"Invalid Shop processing {field}: {label}")
    for field in ("sourceAssetPath", "reusedFrom"):
        value = processing.get(field) if field == "sourceAssetPath" else record.get(field)
        if value is None:
            continue
        if not isinstance(value, str) or Path(value).is_absolute():
            errors.append(f"Unsafe Shop {field}: {label}")
            continue
        path = (ROOT / value).resolve()
        roots = [(ROOT / "images" / name).resolve() for name in ("personalization", "interests")]
        if not any(path.is_relative_to(root) for root in roots) or not path.is_file():
            errors.append(f"Missing or unsafe Shop {field}: {label}")


def validate_shop() -> tuple[list[str], list[str], dict[str, int]]:
    errors: list[str] = []
    warnings: list[str] = []
    manifest = read_json(ROOT / "manifests" / "shop.json")
    metadata = read_json(SHOP_SOURCES)
    for label, document in (("manifest", manifest), ("metadata", metadata)):
        if document.get("version") != 1 or document.get("collection") != "shop":
            errors.append(f"Invalid Shop {label} header")
    if manifest.get("defaultCategory") != metadata.get("defaultCategory"):
        errors.append("Shop defaultCategory differs between manifest and metadata")
    categories = manifest.get("categories")
    sources = metadata.get("images")
    if not isinstance(categories, list):
        errors.append("Shop categories must be an array")
        categories = []
    if not isinstance(sources, list):
        errors.append("Shop metadata images must be an array")
        sources = []
    if not isinstance(metadata.get("categories"), list):
        errors.append("Shop metadata categories must be an array")
    else:
        # The source catalog is the generator input. Verify that a checked-in
        # manifest was regenerated after its structure changed.
        structure = deepcopy(categories)
        if all(isinstance(category, dict) for category in structure):
            for category in structure:
                for section in category.get("sections", []) if isinstance(category.get("sections"), list) else []:
                    if isinstance(section, dict) and isinstance(section.get("items"), list):
                        for item in section["items"]:
                            if isinstance(item, dict):
                                item.pop("imagePath", None)
            if structure != metadata["categories"]:
                errors.append("Shop manifest structure differs from source catalog; regenerate it")

    existing_by_path: dict[str, str] = {}
    for row in read_json(SOURCES)["images"]:
        existing_by_path[f"images/personalization/{row['id']}.webp"] = row["originalUrl"].split("?", 1)[0]
    for row in read_json(INTEREST_SOURCES)["images"]:
        existing_by_path[row["imagePath"]] = row["originalUrl"].split("?", 1)[0]
    existing_urls = set(existing_by_path.values())

    source_by_key: dict[tuple[str, str, str], dict] = {}
    source_urls: dict[str, tuple[str, str, str]] = {}
    for index, row in enumerate(sources):
        if not isinstance(row, dict):
            errors.append(f"Shop metadata row {index} is not an object")
            continue
        key = (row.get("categoryId"), row.get("sectionId"), row.get("itemId"))
        if not all(isinstance(part, str) for part in key):
            errors.append(f"Invalid Shop metadata key at row {index}")
            continue
        if key in source_by_key:
            errors.append(f"Duplicate Shop metadata key: {key}")
        source_by_key[key] = row
        original_url = row.get("originalUrl")
        if isinstance(original_url, str):
            if original_url in source_urls:
                errors.append(f"Unplanned repeated Shop original: {key} and {source_urls[original_url]}")
            source_urls[original_url] = key
            original_base = original_url.split("?", 1)[0]
            reused = row.get("reusedFrom")
            if reused is not None and existing_by_path.get(reused) != original_base:
                errors.append(f"Shop reusedFrom does not match source photo: {key}")
            if reused is None and original_base in existing_urls:
                errors.append(f"Unmarked reuse of existing source photo: {key}")

    category_ids: set[str] = set()
    category_by_id: dict[str, dict] = {}
    seen_sources: set[tuple[str, str, str]] = set()
    image_paths: set[Path] = set()
    exact: dict[str, tuple[str, str, str]] = {}
    visual: dict[tuple[str, str, str], int] = {}
    counts = {"categories": 0, "sections": 0, "cards": 0, "banners": 0, "images": 0}

    for category_index, category in enumerate(categories):
        if not isinstance(category, dict):
            errors.append(f"Shop category {category_index} is not an object")
            continue
        category_id = _id(category.get("id"), f"category {category_index}", errors)
        if category_id is None:
            continue
        if category_id in category_ids:
            errors.append(f"Duplicate Shop category ID: {category_id}")
        category_ids.add(category_id)
        category_by_id[category_id] = category
        counts["categories"] += 1
        if not isinstance(category.get("name"), str) or not category["name"].strip():
            errors.append(f"Missing Shop category name: {category_id}")
        if type(category.get("position")) is not int or category["position"] != category_index:
            errors.append(f"Incorrect Shop category position: {category_id}")
        sections = category.get("sections")
        if not isinstance(sections, list):
            errors.append(f"Shop sections must be an array: {category_id}")
            continue
        section_ids: set[str] = set()
        for section_index, section in enumerate(sections):
            if not isinstance(section, dict):
                errors.append(f"Shop section {category_id}/{section_index} is not an object")
                continue
            section_id = _id(section.get("id"), f"section {category_id}/{section_index}", errors)
            if section_id is None:
                continue
            if section_id in section_ids:
                errors.append(f"Duplicate Shop section ID: {category_id}/{section_id}")
            section_ids.add(section_id)
            counts["sections"] += 1
            section_type = section.get("type")
            if section_type not in SECTION_TYPES:
                errors.append(f"Unsupported Shop section type: {category_id}/{section_id}: {section_type}")
                continue
            if section.get("title") is not None and not isinstance(section.get("title"), str):
                errors.append(f"Invalid optional Shop section title: {category_id}/{section_id}")
            if type(section.get("position")) is not int or section["position"] != section_index:
                errors.append(f"Incorrect Shop section position: {category_id}/{section_id}")
            items = section.get("items")
            if not isinstance(items, list):
                errors.append(f"Shop items must be an array: {category_id}/{section_id}")
                continue
            item_ids: set[str] = set()
            for item_index, item in enumerate(items):
                if not isinstance(item, dict):
                    errors.append(f"Shop item {category_id}/{section_id}/{item_index} is not an object")
                    continue
                item_id = _id(item.get("id"), f"item {category_id}/{section_id}/{item_index}", errors)
                if item_id is None:
                    continue
                key = (category_id, section_id, item_id)
                if item_id in item_ids:
                    errors.append(f"Duplicate Shop item ID: {'/'.join(key)}")
                item_ids.add(item_id)
                counts["cards" if section_type == "carousel" else "banners"] += 1
                if not isinstance(item.get("title"), str) or not item["title"].strip():
                    errors.append(f"Missing Shop item title: {'/'.join(key)}")
                if type(item.get("position")) is not int or item["position"] != item_index:
                    errors.append(f"Incorrect Shop item position: {'/'.join(key)}")
                record = source_by_key.get(key)
                image_value = item.get("imagePath", "__missing__")
                if image_value is None:
                    warnings.append(f"Shop imagePath is null: {'/'.join(key)}")
                    if record is not None and record.get("imagePath") is not None:
                        errors.append(f"Shop metadata has image but manifest is null: {'/'.join(key)}")
                    continue
                path = _safe_path(image_value, category_id, item_id, errors)
                if path is None:
                    continue
                if path in image_paths:
                    errors.append(f"Repeated Shop imagePath: {image_value}")
                image_paths.add(path)
                expected_folder = "featured" if section_type == "carousel" else "banners"
                if section_id in REQUIRED_SECTION_TYPES and path.parent.name != expected_folder:
                    errors.append(f"Unexpected Shop image folder: {image_value}")
                if record is None:
                    errors.append(f"Missing Shop source metadata: {'/'.join(key)}")
                else:
                    seen_sources.add(key)
                    if record.get("title") != item.get("title") or record.get("imagePath") != image_value:
                        errors.append(f"Shop metadata/manifest mismatch: {'/'.join(key)}")
                    _metadata(record, key, section_type, errors)
                if not path.is_file() or path.stat().st_size == 0:
                    errors.append(f"Missing or empty Shop image: {image_value}")
                    continue
                try:
                    with Image.open(path) as image:
                        image.load()
                        if image.format != "WEBP" or image.mode != "RGB":
                            errors.append(f"Invalid Shop WebP format/mode: {'/'.join(key)}")
                        if image.size != SECTION_TYPES[section_type]:
                            errors.append(f"Invalid Shop dimensions/ratio: {'/'.join(key)}: {image.size}")
                        if image.info.get("exif"):
                            errors.append(f"EXIF remains in Shop image: {'/'.join(key)}")
                        visual_hash = perceptual_hash(image)
                    checksum = sha256(path)
                    if checksum in exact:
                        errors.append(f"Exact duplicate Shop image: {key} and {exact[checksum]}")
                    exact[checksum] = key
                    for other_key, other_hash in visual.items():
                        if hash_distance(visual_hash, other_hash) <= 5:
                            errors.append(f"Near duplicate Shop image: {key} and {other_key}")
                    visual[key] = visual_hash
                    counts["images"] += 1
                except (OSError, ValueError) as exc:
                    errors.append(f"Cannot decode Shop image {'/'.join(key)}: {exc}")
        if category_id in REQUIRED and not set(REQUIRED[category_id]).issubset(section_ids):
            errors.append(f"Missing required Shop sections in {category_id}")

    if manifest.get("defaultCategory") not in category_ids:
        errors.append("Shop defaultCategory does not reference an existing category")
    for category_id, expected_name in REQUIRED_NAMES.items():
        category = category_by_id.get(category_id)
        if category is None:
            errors.append(f"Missing required Shop category: {category_id}")
            continue
        if category.get("name") != expected_name:
            errors.append(f"Incorrect required Shop category name: {category_id}")
        sections = {s.get("id"): s for s in category.get("sections", []) if isinstance(s, dict)}
        for section_id, expected_titles in REQUIRED[category_id].items():
            section = sections.get(section_id)
            if section is None:
                continue
            if section.get("type") != REQUIRED_SECTION_TYPES[section_id]:
                errors.append(f"Incorrect required Shop section type: {category_id}/{section_id}")
            items = {i.get("id"): i.get("title") for i in section.get("items", []) if isinstance(i, dict)}
            for title in expected_titles:
                slug = "nike-air" if title == "Featured in Nike Air" else re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
                if items.get(slug) != title:
                    errors.append(f"Missing planned Shop item: {category_id}/{section_id}/{slug} ({title})")
    if set(source_by_key) != seen_sources:
        errors.append(f"Shop metadata/image item sets differ: {sorted(set(source_by_key) - seen_sources)}")
    extra = set(IMAGE_ROOT.rglob("*.webp")) - image_paths if IMAGE_ROOT.is_dir() else set()
    if extra:
        errors.append(f"Unreferenced Shop images: {', '.join(sorted(str(p.relative_to(ROOT)) for p in extra))}")
    return errors, warnings, counts
