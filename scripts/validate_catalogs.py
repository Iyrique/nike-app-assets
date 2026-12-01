"""Validate the two Men product catalogs and their photo credits."""

from __future__ import annotations

import re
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


def validate_catalogs() -> tuple[list[str], dict[str, int]]:
    errors: list[str] = []
    counts = {"catalogs": 0, "products": 0, "uniqueProducts": 0, "images": 0}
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
    all_catalog_ids: set[str] = set()
    image_checksums: dict[str, str] = {}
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
                if previous is not None and previous != product_id:
                    errors.append(f"Different products reuse identical image: {previous}, {product_id}")
                image_checksums[checksum] = product_id
            previous = all_products.get(product_id)
            if previous is None:
                all_products[product_id] = product
            elif any(previous.get(field) != product.get(field) for field in
                     ("name", "description", "imagePath", "price", "currency", "colorsCount", "inStock")):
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
    source_ids: set[str] = set()
    for row in sources:
        if not isinstance(row, dict):
            errors.append("Invalid product source record")
            continue
        product_id = row.get("id")
        if product_id in source_ids:
            errors.append(f"Duplicate product source ID: {product_id}")
        source_ids.add(product_id)
        product = all_products.get(product_id)
        if product is None or row.get("name") != product.get("name") or row.get("imagePath") != product.get("imagePath"):
            errors.append(f"Product source/manifest mismatch: {product_id}")
        for field in ("author", "sourcePage", "originalUrl", "downloadUrl", "license", "licenseUrl"):
            if not isinstance(row.get(field), str) or not row[field].strip():
                errors.append(f"Missing product source {field}: {product_id}")
        if (row.get("source") != "Wikimedia Commons" or row.get("license") not in LICENSES
                or not _url(row.get("sourcePage"), {"commons.wikimedia.org"})
                or not _url(row.get("originalUrl"), {"upload.wikimedia.org"})
                or not _url(row.get("downloadUrl"), {"thumb.wikimedia.org", "upload.wikimedia.org"})
                or not _url(row.get("licenseUrl"), {"creativecommons.org"})):
            errors.append(f"Invalid product source or license: {product_id}")
        reused = row.get("reusedFrom")
        if reused is not None and (_safe_file(reused, ROOT / "images") is None
                                   or not (ROOT / reused).is_file()):
            errors.append(f"Missing reused image: {product_id}: {reused}")
    if source_ids != set(all_products):
        errors.append(f"Product source IDs differ from catalogs: {source_ids ^ set(all_products)}")
    counts["images"] = len(image_checksums)
    return errors, counts
