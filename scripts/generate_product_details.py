"""Generate product detail manifests and product photo credits from curated metadata."""

from __future__ import annotations

import logging
import re
import textwrap

from common import ROOT, read_json, write_json

LOG = logging.getLogger("generate_product_details")
PRODUCT_SOURCES = ROOT / "metadata/product_sources.json"
PRODUCT_MANIFESTS = ROOT / "manifests/products"
PRODUCT_ID = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*\Z")


def attribution(records: list[dict]) -> str:
    lines = [
        "# Product photograph credits and licenses",
        "",
        "These photographs are from Wikimedia Commons. New product-detail images were",
        "reoriented, fit on 800 × 1000 px neutral canvases without stretching or cropping",
        "the products, converted to RGB WebP at quality 82, and saved without EXIF.",
        "The Nike Sportswear Cap was adapted from the existing Interests asset. The",
        "Air Max 90 Black gallery also reuses an existing Shop WebP with a tighter",
        "crop; its processing settings are recorded in metadata/shop_sources.json.",
        "The repository MIT license does not replace the photographs'",
        "licenses. The WebP derivatives retain the licenses listed below.",
        "",
        "| Product | Author | Original photograph | License | Local image |",
        "| --- | --- | --- | --- | --- |",
    ]
    for record in records:
        sources = [record, *record.get("galleryImages", [])]
        for source in sources:
            name = record["name"].replace("|", "\\|")
            author = source["author"].replace("|", "\\|")
            lines.append(
                f"| {name} | {author} | [Commons file](<{source['sourcePage']}>) "
                f"| [{source['license']}](<{source['licenseUrl']}>) "
                f"| `{source['imagePath']}` |"
            )
    for record in records:
        details = record.get("details")
        if details is None:
            continue
        lines.append("")
        gallery_paths = {path for variant in details["variants"] for path in variant["images"]}
        if gallery_paths == {record["imagePath"]}:
            lines.append(f"The {record['name']} detail reuses its catalog image without a second file.")
        for source in [record, *record.get("galleryImages", [])]:
            original_size = source.get("originalResolution")
            rendition_size = source.get("renditionResolution")
            if original_size and rendition_size:
                lines.append(
                    f"`{source['imagePath']}`: source {original_size[0]} × {original_size[1]} px, "
                    f"processed input {rendition_size[0]} × {rendition_size[1]} px, "
                    "WebP 800 × 1000 px."
                )
        if note := record.get("detailNote"):
            lines.extend(textwrap.wrap(note, width=80))
    lines.extend([
        "",
        "When reusing CC BY or CC BY-SA photographs, retain the author, source page, license",
        "link, and notice of the WebP conversion and reframing. Adapted CC BY-SA images must",
        "be shared under the applicable ShareAlike license. Original and rendition URLs,",
        "plus reuse details, are in `metadata/product_sources.json`.",
        "",
    ])
    return "\n".join(lines)


def generate() -> int:
    records = read_json(PRODUCT_SOURCES)["images"]
    generated = 0
    for record in records:
        details = record.get("details")
        if details is None:
            continue
        product_id = record["id"]
        if not PRODUCT_ID.fullmatch(product_id):
            raise ValueError(f"Invalid product ID: {product_id!r}")
        if not isinstance(details, dict):
            raise ValueError(f"Invalid detail metadata: {product_id}")
        write_json(PRODUCT_MANIFESTS / f"{product_id}.json", {
            "version": 1,
            "id": product_id,
            "name": record["name"],
            "defaultVariant": details["defaultVariant"],
            "variants": details["variants"],
        })
        generated += 1
    (ROOT / "PRODUCT_ATTRIBUTION.md").write_text(attribution(records), encoding="utf-8")
    LOG.info("Generated %d product detail manifest(s) and photo credits", generated)
    return generated


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    generate()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
