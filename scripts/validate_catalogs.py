"""Validate Men product catalogs, detail manifests, and photo credits."""

from __future__ import annotations

import re
from collections import defaultdict
from pathlib import Path
from urllib.parse import urlsplit

from PIL import Image

from common import ROOT, read_json, sha256

CATALOGS = {
    "best-sellers": ("men-best-sellers", ("all", "clothing", "shoes", "accessories")),
    "shoes": ("men-shoes", ("all", "lifestyle", "running", "training", "basketball")),
}
LICENSES = {"CC0", "CC BY 2.0", "CC BY-SA 3.0", "CC BY-SA 4.0"}
ID = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*\Z")


def _safe_file(value: object, directory: Path) -> Path | None:
    if not isinstance(value, str) or not value or Path(value).is_absolute():
        return None
    path = (ROOT / value).resolve()
    return path if path.is_relative_to(directory.resolve()) else None


def _url(value: object, hosts: set[str]) -> bool:
    parsed = urlsplit(value if isinstance(value, str) else "")
    return parsed.scheme == "https" and parsed.hostname in hosts


def _detail_image(value: object, label: str, errors: list[str]) -> Path | None:
    path = _safe_file(value, ROOT / "images")
    if path is None or path.suffix != ".webp" or not path.is_file():
        errors.append(f"Missing or unsafe detail image: {label}: {value!r}")
        return None
    try:
        with Image.open(path) as asset:
            asset.load()
            if asset.format != "WEBP" or asset.mode != "RGB" or asset.size != (800, 1000):
                errors.append(f"Invalid detail WebP format or dimensions: {label}")
            if asset.info.get("exif"):
                errors.append(f"EXIF remains in detail image: {label}")
    except OSError as exc:
        errors.append(f"Cannot decode detail image {label}: {exc}")
        return None
    return path


def _photo_source(row: dict, label: str, errors: list[str], require_resolution: bool = False) -> None:
    for field in ("author", "sourcePage", "originalUrl", "downloadUrl", "license", "licenseUrl"):
        if not isinstance(row.get(field), str) or not row[field].strip():
            errors.append(f"Missing product source {field}: {label}")
    if (row.get("source") != "Wikimedia Commons" or row.get("license") not in LICENSES
            or not _url(row.get("sourcePage"), {"commons.wikimedia.org"})
            or not _url(row.get("originalUrl"), {"upload.wikimedia.org"})
            or not _url(row.get("downloadUrl"), {"thumb.wikimedia.org", "upload.wikimedia.org"})
            or not _url(row.get("licenseUrl"), {"creativecommons.org"})):
        errors.append(f"Invalid product source or license: {label}")
    for field in ("originalResolution", "renditionResolution"):
        size = row.get(field)
        if require_resolution and size is None:
            errors.append(f"Missing product source {field}: {label}")
        if size is not None and (not isinstance(size, list) or len(size) != 2
                                 or any(type(side) is not int or side < 1 for side in size)):
            errors.append(f"Invalid product source {field}: {label}")
    reused = row.get("reusedFrom")
    if reused is not None and (_safe_file(reused, ROOT / "images") is None
                               or not (ROOT / reused).is_file()):
        errors.append(f"Missing reused image: {label}: {reused}")


def validate_catalogs() -> tuple[list[str], dict[str, int]]:
    errors: list[str] = []
    counts = {"catalogs": 0, "products": 0, "uniqueProducts": 0, "images": 0,
              "details": 0, "detailImages": 0}
    shop = read_json(ROOT / "manifests/shop.json")
    men = next((row for row in shop.get("categories", []) if row.get("id") == "men"), None)
    if not isinstance(men, dict):
        return ["Missing Men Shop category"], counts
    links = {}
    for section in men.get("sections", []):
        for item in section.get("items", []):
            if "catalogPath" in item:
                links[(section.get("id"), item.get("id"))] = item["catalogPath"]
    expected_links = {
        ("featured", "best-sellers"): "manifests/catalogs/best-sellers.json",
        ("collections", "shoes"): "manifests/catalogs/shoes.json",
    }
    if links != expected_links:
        errors.append(f"Incorrect Men Shop catalogPath links: {links!r}")
    for category in shop.get("categories", []):
        if category.get("id") == "men":
            continue
        for section in category.get("sections", []):
            if any("catalogPath" in item for item in section.get("items", [])):
                errors.append(f"Unexpected catalogPath in Shop category {category.get('id')}")

    all_products: dict[str, dict] = {}
    product_catalogs: dict[str, set[str]] = defaultdict(set)
    all_catalog_ids: set[str] = set()
    image_checksums: dict[str, tuple[str, Path]] = {}
    for slug, (expected_id, expected_categories) in CATALOGS.items():
        relative = f"manifests/catalogs/{slug}.json"
        path = _safe_file(relative, ROOT / "manifests/catalogs")
        if path is None or not path.is_file():
            errors.append(f"Missing catalog: {relative}")
            continue
        catalog = read_json(path)
        counts["catalogs"] += 1
        if type(catalog.get("version")) is not int or catalog["version"] < 1:
            errors.append(f"Invalid catalog version: {slug}")
        catalog_id = catalog.get("id")
        if catalog_id != expected_id or catalog_id in all_catalog_ids:
            errors.append(f"Invalid or duplicate catalog ID: {catalog_id}")
        all_catalog_ids.add(catalog_id)
        if catalog.get("title") != ("Best Sellers" if slug == "best-sellers" else "Shoes"):
            errors.append(f"Invalid catalog title: {slug}")
        if catalog.get("defaultCategory") != "all":
            errors.append(f"Invalid defaultCategory: {slug}")
        categories = catalog.get("categories")
        if not isinstance(categories, list):
            errors.append(f"Missing catalog categories: {slug}")
            continue
        category_ids = []
        for index, category in enumerate(categories):
            if not isinstance(category, dict):
                errors.append(f"Invalid category object: {slug}/{index}")
                continue
            category_id = category.get("id")
            category_ids.append(category_id)
            if (not isinstance(category_id, str) or not ID.fullmatch(category_id)
                    or not isinstance(category.get("name"), str) or not category["name"].strip()
                    or type(category.get("position")) is not int or category["position"] != index):
                errors.append(f"Invalid category: {slug}/{index}")
        if tuple(category_ids) != expected_categories:
            errors.append(f"Incorrect or duplicate category IDs: {slug}: {category_ids}")
        products = catalog.get("products")
        if not isinstance(products, list) or len(products) != 6:
            errors.append(f"Catalog must contain six products: {slug}")
            continue
        local_ids: set[str] = set()
        populated_categories: set[str] = set()
        for index, product in enumerate(products):
            if not isinstance(product, dict):
                errors.append(f"Invalid product object: {slug}/{index}")
                continue
            product_id = product.get("id")
            label = f"{slug}/{product_id}"
            counts["products"] += 1
            if not isinstance(product_id, str) or not ID.fullmatch(product_id):
                errors.append(f"Invalid product ID: {label}")
                continue
            if product_id in local_ids:
                errors.append(f"Duplicate product ID in {slug}: {product_id}")
            local_ids.add(product_id)
            product_catalogs[product_id].add(slug)
            for key in ("name", "description"):
                if not isinstance(product.get(key), str) or not product[key].strip():
                    errors.append(f"Missing {key}: {label}")
            if type(product.get("position")) is not int or product["position"] != index:
                errors.append(f"Incorrect product position: {label}")
            membership = product.get("categoryIds")
            if (not isinstance(membership, list) or not membership
                    or any(not isinstance(value, str) or value not in category_ids or value == "all"
                           for value in membership)
                    or len(set(membership)) != len(membership)):
                errors.append(f"Invalid categoryIds: {label}: {membership!r}")
            else:
                populated_categories.update(membership)
            if (type(product.get("price")) not in {int, float} or product["price"] < 0
                    or product.get("currency") != "USD"
                    or type(product.get("colorsCount")) is not int or product["colorsCount"] < 1
                    or type(product.get("inStock")) is not bool):
                errors.append(f"Invalid price, currency, colorsCount or inStock: {label}")
            image_value = product.get("imagePath")
            image = _safe_file(image_value, ROOT / "images")
            if image is None or image.suffix != ".webp" or not image.is_file():
                errors.append(f"Missing or unsafe product imagePath: {label}: {image_value!r}")
            else:
                try:
                    with Image.open(image) as asset:
                        asset.load()
                        if asset.format != "WEBP" or asset.mode != "RGB" or asset.size != (800, 1000):
                            errors.append(f"Invalid product WebP format or dimensions: {label}")
                        if asset.info.get("exif"):
                            errors.append(f"EXIF remains in product image: {label}")
                except OSError as exc:
                    errors.append(f"Cannot decode product image {label}: {exc}")
                checksum = sha256(image)
                previous = image_checksums.get(checksum)
                if previous is not None and previous[0] != product_id:
                    errors.append(f"Different products reuse identical image: {previous[0]}, {product_id}")
                elif previous is not None and previous[1] != image:
                    errors.append(f"Duplicate product image file: {previous[1]}, {image}")
                image_checksums[checksum] = (product_id, image)
            previous = all_products.get(product_id)
            if previous is None:
                all_products[product_id] = product
            elif any(previous.get(field) != product.get(field) for field in
                     ("name", "description", "imagePath", "detailsPath", "price", "currency", "colorsCount", "inStock")):
                errors.append(f"Shared product differs between catalogs: {product_id}")
        if populated_categories != set(category_ids) - {"all"}:
            errors.append(f"Empty filter category in {slug}: {set(category_ids) - {'all'} - populated_categories}")

    counts["uniqueProducts"] = len(all_products)
    source_document = read_json(ROOT / "metadata/product_sources.json")
    if source_document.get("version") != 1 or source_document.get("collection") != "product-sources":
        errors.append("Invalid product source metadata header")
    sources = source_document.get("images")
    if not isinstance(sources, list):
        return errors + ["Product sources must be an array"], counts
    source_by_id: dict[str, dict] = {}
    credited_paths: set[str] = set()
    credited_by_product: dict[str, set[str]] = defaultdict(set)
    extra_source_paths: set[str] = set()
    photo_source_ids: set[str] = set()
    for row in sources:
        if not isinstance(row, dict):
            errors.append("Invalid product source record")
            continue
        product_id = row.get("id")
        if not isinstance(product_id, str) or not ID.fullmatch(product_id):
            errors.append(f"Invalid product source ID: {product_id!r}")
            continue
        if product_id in source_by_id:
            errors.append(f"Duplicate product source ID: {product_id}")
        source_by_id[product_id] = row
        if product_id in photo_source_ids:
            errors.append(f"Duplicate photo source ID: {product_id}")
        photo_source_ids.add(product_id)
        product = all_products.get(product_id)
        if product is None or row.get("name") != product.get("name") or row.get("imagePath") != product.get("imagePath"):
            errors.append(f"Product source/manifest mismatch: {product_id}")
        photo_sources = [row]
        extra_sources = row.get("galleryImages", [])
        if not isinstance(extra_sources, list):
            errors.append(f"galleryImages must be an array: {product_id}")
            extra_sources = []
        for index, extra in enumerate(extra_sources):
            if not isinstance(extra, dict):
                errors.append(f"Invalid gallery source: {product_id}/{index}")
                continue
            extra_id = extra.get("id")
            if not isinstance(extra_id, str) or not ID.fullmatch(extra_id):
                errors.append(f"Invalid gallery source ID: {product_id}/{index}: {extra_id!r}")
            elif extra_id in photo_source_ids:
                errors.append(f"Duplicate photo source ID: {extra_id}")
            else:
                photo_source_ids.add(extra_id)
            photo_sources.append(extra)
            path_value = extra.get("imagePath")
            if isinstance(path_value, str):
                extra_source_paths.add(path_value)
        for photo in photo_sources:
            path_value = photo.get("imagePath")
            label = f"{product_id}/{path_value}"
            _photo_source(photo, label, errors, require_resolution="details" in row)
            if (_safe_file(path_value, ROOT / "images") is None
                    or not isinstance(path_value, str) or not path_value.endswith(".webp")):
                errors.append(f"Invalid product source imagePath: {label}")
            elif path_value in credited_paths:
                errors.append(f"Duplicate product source imagePath: {label}")
            else:
                credited_paths.add(path_value)
                credited_by_product[product_id].add(path_value)
    if set(source_by_id) != set(all_products):
        errors.append(f"Product source IDs differ from catalogs: {set(source_by_id) ^ set(all_products)}")

    referenced_details: set[Path] = set()
    detail_image_paths: set[str] = set()
    for product_id, product in all_products.items():
        details_metadata = source_by_id.get(product_id, {}).get("details")
        details_value = product.get("detailsPath")
        if details_metadata is None and details_value is None:
            continue
        expected_path = f"manifests/products/{product_id}.json"
        if details_value != expected_path:
            errors.append(f"Incorrect or missing detailsPath: {product_id}: {details_value!r}")
            continue
        detail_path = _safe_file(details_value, ROOT / "manifests/products")
        if detail_path is None or not detail_path.is_file():
            errors.append(f"Missing or unsafe detail manifest: {product_id}: {details_value!r}")
            continue
        referenced_details.add(detail_path)
        counts["details"] += 1
        if not isinstance(details_metadata, dict):
            errors.append(f"Missing detail source metadata: {product_id}")
            continue
        expected_catalogs = details_metadata.get("catalogs")
        if (not isinstance(expected_catalogs, list) or not expected_catalogs
                or any(not isinstance(slug, str) or slug not in CATALOGS for slug in expected_catalogs)
                or len(set(expected_catalogs)) != len(expected_catalogs)
                or set(expected_catalogs) != product_catalogs[product_id]):
            errors.append(f"Detail catalog membership mismatch: {product_id}: {expected_catalogs!r}")
        try:
            detail = read_json(detail_path)
        except (OSError, ValueError) as exc:
            errors.append(f"Invalid detail JSON: {product_id}: {exc}")
            continue
        if not isinstance(detail, dict):
            errors.append(f"Detail manifest must be an object: {product_id}")
            continue
        if (set(detail) != {"version", "id", "name", "defaultVariant", "variants"}
                or type(detail.get("version")) is not int or detail["version"] != 1
                or detail.get("id") != product_id or detail.get("name") != product.get("name")):
            errors.append(f"Invalid detail manifest header: {product_id}")
        if (detail.get("defaultVariant") != details_metadata.get("defaultVariant")
                or detail.get("variants") != details_metadata.get("variants")):
            errors.append(f"Detail manifest differs from source metadata: {product_id}")
        variants = detail.get("variants")
        if not isinstance(variants, list) or not variants:
            errors.append(f"Detail variants must be a nonempty array: {product_id}")
            continue
        if product.get("colorsCount") != len(variants):
            errors.append(f"colorsCount differs from detail variants: {product_id}")
        variant_ids: set[str] = set()
        default_preview = None
        for index, variant in enumerate(variants):
            label = f"{product_id}/{index}"
            if not isinstance(variant, dict):
                errors.append(f"Invalid detail variant: {label}")
                continue
            variant_id = variant.get("id")
            if not isinstance(variant_id, str) or not ID.fullmatch(variant_id):
                errors.append(f"Invalid detail variant ID: {label}: {variant_id!r}")
            elif variant_id in variant_ids:
                errors.append(f"Duplicate detail variant ID: {product_id}/{variant_id}")
            else:
                variant_ids.add(variant_id)
            if not isinstance(variant.get("name"), str) or not variant["name"].strip():
                errors.append(f"Invalid detail variant name: {label}")
            preview = variant.get("previewImagePath")
            images = variant.get("images")
            if not isinstance(images, list) or not images:
                errors.append(f"Detail images must be a nonempty array: {label}")
                images = []
            if preview not in images:
                errors.append(f"Preview image is absent from images: {label}")
                _detail_image(preview, f"{label}/preview", errors)
            if variant_id == detail.get("defaultVariant"):
                default_preview = preview
            local_images: set[str] = set()
            for image_value in images:
                if not isinstance(image_value, str):
                    errors.append(f"Invalid detail image path: {label}: {image_value!r}")
                    continue
                if image_value in local_images:
                    errors.append(f"Duplicate image within detail variant: {label}: {image_value}")
                local_images.add(image_value)
                if image_value in detail_image_paths:
                    errors.append(f"Image reused across detail variants or products: {image_value}")
                detail_image_paths.add(image_value)
                if image_value not in credited_by_product[product_id]:
                    errors.append(f"Missing product-specific photo credit: {product_id}/{image_value}")
                image = _detail_image(image_value, f"{label}/{image_value}", errors)
                if image is not None:
                    checksum = sha256(image)
                    previous = image_checksums.get(checksum)
                    if previous is not None and previous[1] != image:
                        errors.append(f"Duplicate WebP files: {previous[1]}, {image}")
                    image_checksums[checksum] = (product_id, image)
        if not isinstance(detail.get("defaultVariant"), str) or detail["defaultVariant"] not in variant_ids:
            errors.append(f"defaultVariant is absent from variants: {product_id}")
        if default_preview != product.get("imagePath"):
            errors.append(f"Catalog imagePath differs from default preview: {product_id}")

    extra_manifests = set((ROOT / "manifests/products").glob("*.json")) - referenced_details
    for path in sorted(extra_manifests):
        errors.append(f"Unreferenced detail manifest: {path.relative_to(ROOT)}")
    for path in sorted(extra_source_paths - detail_image_paths):
        errors.append(f"Unreferenced gallery photo source: {path}")
    counts["images"] = len(image_checksums)
    counts["detailImages"] = len(detail_image_paths)
    return errors, counts
