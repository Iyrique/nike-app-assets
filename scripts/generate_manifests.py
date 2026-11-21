"""Build JSON manifests and a readable photo attribution index."""

from __future__ import annotations

import logging
from collections import defaultdict

from PIL import Image

from common import EXPECTED_COUNTS, ROOT, SOURCES, image_path, read_json, write_json

LOG = logging.getLogger("generate_manifests")
CATEGORY_ORDER = ["running", "training", "basketball", "sneakers", "sports-lifestyle"]
TILE_PATTERN = ["large", "small", "medium", "small", "medium", "large", "small", "medium", "small", "large", "medium"]


def attribution(records: list[dict[str, str]]) -> str:
    lines = [
        "# Photo credits and licenses",
        "",
        "All images come from Wikimedia Commons. Each source page and license is linked below.",
        "The repository copies were resized to a maximum side of 1200 px, converted to WebP",
        "at quality 82, and stripped of EXIF metadata. These changes are indicated here for",
        "licenses requiring attribution. The photographs retain their own licenses; see each",
        "file's source page for any additional notices.",
        "",
        "| Asset | Author | Photograph and source page | License |",
        "| --- | --- | --- | --- |",
    ]
    for record in records:
        author = record["author"].replace("|", "\\|")
        title = record["originalTitle"].removeprefix("File:").replace("|", "\\|").replace("[", "\\[").replace("]", "\\]")
        lines.append(
            f"| `{record['id']}` | {author} | [{title}](<{record['sourcePage']}>) "
            f"| [{record['license']}](<{record['licenseUrl']}>) |"
        )
    lines.extend(["", "CC BY and CC BY-SA images require credit and a license link when reused.",
                  "CC BY-SA adaptations must be shared under the applicable ShareAlike terms.",
                  "CC0 files do not require attribution, but their provenance is listed for clarity.", ""])
    return "\n".join(lines)


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    records: list[dict[str, str]] = read_json(SOURCES)["images"]
    by_category: dict[str, list[dict[str, str]]] = defaultdict(list)
    for record in records:
        by_category[record["category"]].append(record)
    counts = {category: len(by_category[category]) for category in EXPECTED_COUNTS}
    if counts != EXPECTED_COUNTS:
        raise ValueError(f"Incorrect source counts: {counts}; expected {EXPECTED_COUNTS}")
    ordered = [
        by_category[category][round_number]
        for round_number in range(max(EXPECTED_COUNTS.values()))
        for category in CATEGORY_ORDER
        if round_number < len(by_category[category])
    ]
    entries = []
    for position, record in enumerate(ordered):
        path = image_path(record["id"])
        if not path.is_file():
            raise FileNotFoundError(f"Missing processed image: {path}")
        with Image.open(path) as image:
            width, height = image.size
        ratio = width / height
        tile = TILE_PATTERN[position % len(TILE_PATTERN)]
        if tile == "large" and ratio > 1.6:
            tile = "medium"
        entries.append({
            "id": record["id"],
            "path": f"images/personalization/{record['id']}.webp",
            "category": record["category"],
            "tile": tile,
            "position": position,
            "aspectRatio": round(ratio, 6),
        })
    manifest_dir = ROOT / "manifests"
    write_json(manifest_dir / "personalization.json", {
        "version": 1, "collection": "personalization", "layout": "mosaic", "images": entries,
    })
    for name in ("products", "collections"):
        write_json(manifest_dir / f"{name}.json", {"version": 1, "collection": name, "items": []})
    (ROOT / "ATTRIBUTION.md").write_text(attribution(records), encoding="utf-8")
    LOG.info("Generated %d Personalization entries and two empty future manifests", len(entries))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
