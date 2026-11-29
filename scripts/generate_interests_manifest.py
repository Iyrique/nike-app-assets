"""Build the Interests Selection manifest and human-readable photo credits."""

from __future__ import annotations

import logging

from common import (
    INTEREST_CATEGORIES, INTEREST_SOURCES, ROOT, interest_image_path,
    read_json, write_json,
)

LOG = logging.getLogger("generate_interests_manifest")


def attribution(records: list[dict]) -> str:
    lines = [
        "# Interests photo credits and licenses",
        "",
        "These images come from Wikimedia Commons. Each was reoriented according to EXIF,",
        "cropped to a square, converted to RGB, resized to 512 × 512 px, encoded as WebP",
        "at quality 85, and stripped of EXIF metadata. The photographs retain their own",
        "licenses; the repository MIT license does not replace them.",
        "",
        "| Interest | Author | Source photograph | License | Representation |",
        "| --- | --- | --- | --- | --- |",
    ]
    for row in records:
        if row.get("imagePath") is None:
            continue
        author = row["author"].replace("|", "\\|").replace("\n", " ")
        title = row["sourcePage"].split("/File:")[-1].replace("_", " ").replace("|", "\\|")
        note = row["representationNote"].replace("|", "\\|")
        lines.append(
            f"| {row['name']} | {author} | [{title}](<{row['sourcePage']}>) "
            f"| [{row['license']}](<{row['licenseUrl']}>) | {row['representation']}: {note} |"
        )
    lines.extend([
        "",
        "For CC BY and CC BY-SA files, retain the author, source link, license link, and",
        "notice of the square crop and WebP conversion when reusing the images.",
        "CC BY-SA adaptations must follow the applicable ShareAlike terms.",
        "The detailed source and rendition URLs are in `metadata/interest_sources.json`.",
        "",
    ])
    return "\n".join(lines)


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    records = read_json(INTEREST_SOURCES)["images"]
    by_id = {row["id"]: row for row in records}
    if len(by_id) != len(records):
        raise ValueError("Duplicate Interests metadata ID")
    expected = dict(INTEREST_CATEGORIES)
    if set(by_id) - set(expected):
        raise ValueError(f"Unknown Interests metadata IDs: {sorted(set(by_id) - set(expected))}")

    categories = []
    for position, (asset_id, name) in enumerate(sorted(INTEREST_CATEGORIES, key=lambda item: item[1].casefold())):
        record = by_id.get(asset_id)
        image_path = None
        if record:
            if record["name"] != name:
                raise ValueError(f"Unexpected category name: {asset_id}")
            image_path = record.get("imagePath")
            if image_path is not None:
                expected_path = f"images/interests/{asset_id}.webp"
                if image_path != expected_path or not interest_image_path(asset_id).is_file():
                    raise ValueError(f"Missing or unexpected Interests image: {asset_id}")
        if image_path is None:
            LOG.warning("Missing image: %s", asset_id)
        categories.append({"id": asset_id, "name": name, "imagePath": image_path, "position": position})

    write_json(ROOT / "manifests" / "interests.json", {
        "version": 1, "collection": "interests", "categories": categories,
    })
    (ROOT / "INTERESTS_ATTRIBUTION.md").write_text(attribution(records), encoding="utf-8")
    LOG.info("Generated %d Interests categories", len(categories))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
