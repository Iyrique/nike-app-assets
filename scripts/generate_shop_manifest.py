"""Generate Shop's Codable manifest and readable photograph credits."""

from __future__ import annotations

import logging
from pathlib import Path

from common import ROOT, SHOP_SOURCES, read_json, write_json

LOG = logging.getLogger("generate_shop_manifest")


def safe_path(value: str) -> Path:
    if not isinstance(value, str) or Path(value).is_absolute():
        raise ValueError(f"Invalid Shop imagePath: {value}")
    path = (ROOT / value).resolve()
    if not path.is_relative_to((ROOT / "images" / "shop").resolve()):
        raise ValueError(f"Unsafe Shop imagePath: {value}")
    return path


def attribution(records: list[dict]) -> str:
    lines = [
        "# Shop photo credits and licenses", "",
        "Photographs are from Wikimedia Commons. Each Shop file was reoriented according",
        "to EXIF, cropped without distortion, converted to RGB, resized to either",
        "800 × 1000 or 1200 × 400 px, and encoded as WebP at quality 85 without EXIF.",
        "The repository MIT license does not replace the photographs' licenses.", "",
        "| Category | Section | Item | Author | Original photograph | License | Match |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in records:
        if row.get("imagePath") is None:
            continue
        def cell(value: str) -> str:
            return str(value).replace("|", "\\|").replace("\n", " ")
        lines.append(
            f"| {cell(row['categoryId'])} | {cell(row['sectionId'])} | {cell(row['title'])} "
            f"| {cell(row['author'])} | [Commons file](<{row['sourcePage']}>) "
            f"| [{row['license']}](<{row['licenseUrl']}>) "
            f"| {row['representation']}: {cell(row['representationNote'])} |"
        )
    lines.extend([
        "", "For CC BY and CC BY-SA photographs, retain the author, original page, license",
        "link, and notice of cropping and WebP conversion when reusing the files.",
        "CC BY-SA adaptations must follow the applicable ShareAlike terms.",
        "Detailed original and rendition URLs and processing parameters are in",
        "`metadata/shop_sources.json`.", "",
    ])
    return "\n".join(lines)


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    source = read_json(SHOP_SOURCES)
    records = source["images"]
    by_key = {(row["categoryId"], row["sectionId"], row["itemId"]): row for row in records}
    if len(by_key) != len(records):
        raise ValueError("Duplicate Shop source metadata key")
    categories = []
    consumed = set()
    for category in source["categories"]:
        sections = []
        for section in category["sections"]:
            items = []
            for item in section["items"]:
                key = (category["id"], section["id"], item["id"])
                row = by_key.get(key)
                path_value = row.get("imagePath") if row else None
                if row:
                    consumed.add(key)
                    if row["title"] != item["title"]:
                        raise ValueError(f"Shop metadata title mismatch: {key}")
                if path_value is not None and not safe_path(path_value).is_file():
                    raise ValueError(f"Missing Shop image: {path_value}")
                if path_value is None:
                    LOG.warning("Missing licensed image: %s", key)
                generated_item = {"id": item["id"], "title": item["title"],
                                  "imagePath": path_value, "position": item["position"]}
                if "catalogPath" in item:
                    generated_item["catalogPath"] = item["catalogPath"]
                items.append(generated_item)
            sections.append({"id": section["id"], "title": section["title"],
                             "type": section["type"], "position": section["position"],
                             "items": items})
        categories.append({"id": category["id"], "name": category["name"],
                           "position": category["position"], "sections": sections})
    if consumed != set(by_key):
        raise ValueError(f"Unreferenced Shop source metadata: {sorted(set(by_key) - consumed)}")
    write_json(ROOT / "manifests" / "shop.json", {
        "version": 1, "collection": "shop",
        "defaultCategory": source["defaultCategory"], "categories": categories,
    })
    (ROOT / "SHOP_ATTRIBUTION.md").write_text(attribution(records), encoding="utf-8")
    LOG.info("Generated %d categories, %d Shop items", len(categories), len(records))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
