"""Download and fit licensed product-detail photographs on 800 × 1000 WebP canvases."""

from __future__ import annotations

import logging
from pathlib import Path

from PIL import Image, ImageOps

from collect_images import download, download_path
from common import ROOT, read_json

LOG = logging.getLogger("process_product_details")
SOURCES = ROOT / "metadata/product_sources.json"
DOWNLOADS = ROOT / ".cache/product_downloads"
PRODUCT_IMAGES = ROOT / "images/products"
CANVAS = (800, 1000)
CONTENT_BOX = (760, 960)
BACKGROUND = "#f4f4f4"
QUALITY = 82


def processed_path(record: dict) -> Path:
    value = record["imagePath"]
    if not isinstance(value, str) or Path(value).is_absolute():
        raise ValueError(f"Invalid product imagePath: {value!r}")
    path = (ROOT / value).resolve()
    if not path.is_relative_to(PRODUCT_IMAGES.resolve()) or path.suffix != ".webp":
        raise ValueError(f"Unsafe product imagePath: {value!r}")
    return path


def process(record: dict) -> None:
    target = processed_path(record)
    if target.is_file():
        LOG.info("Already processed: %s", record["id"])
        return
    processing = record.get("processing", {})
    expected = {
        "orientationCorrected": True,
        "fit": "contain",
        "contentBox": list(CONTENT_BOX),
        "canvasSize": list(CANVAS),
        "background": BACKGROUND,
        "format": "WebP",
        "quality": QUALITY,
        "exifRemoved": True,
    }
    if not isinstance(processing, dict) or any(processing.get(key) != value for key, value in expected.items()):
        raise ValueError(f"Unsupported processing settings for {record['id']}")
    download(record, processed_path=target, downloads=DOWNLOADS)
    source_path = download_path(record, DOWNLOADS)
    with Image.open(source_path) as check:
        check.verify()
    with Image.open(source_path) as source:
        image = ImageOps.exif_transpose(source)
        if list(image.size) != record.get("renditionResolution"):
            raise ValueError(f"Source resolution differs from metadata for {record['id']}")
        crop = processing.get("cropBox")
        if crop is not None:
            if (not isinstance(crop, list) or len(crop) != 4
                    or any(type(value) is not int for value in crop)
                    or not (0 <= crop[0] < crop[2] <= image.width)
                    or not (0 <= crop[1] < crop[3] <= image.height)):
                raise ValueError(f"Invalid background crop for {record['id']}: {crop!r}")
            image = image.crop(tuple(crop))
        image.thumbnail(CONTENT_BOX, Image.Resampling.LANCZOS)
        background = Image.new("RGB", CANVAS, BACKGROUND)
        offset = ((CANVAS[0] - image.width) // 2, (CANVAS[1] - image.height) // 2)
        if "A" in image.getbands():
            image = image.convert("RGBA")
            background.paste(image, offset, image.getchannel("A"))
        else:
            background.paste(image.convert("RGB"), offset)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(target.stem + ".tmp.webp")
    try:
        background.save(temporary, format="WEBP", quality=QUALITY, method=6)
        with Image.open(temporary) as check:
            check.verify()
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)
    LOG.info("Processed %s (%d bytes)", record["id"], target.stat().st_size)


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    records = read_json(SOURCES)["images"]
    for product in records:
        if "details" not in product:
            continue
        for photo in [product, *product.get("galleryImages", [])]:
            target = (ROOT / photo["imagePath"]).resolve()
            if not target.is_relative_to((ROOT / "images").resolve()):
                raise ValueError(f"Unsafe product detail image: {photo['imagePath']}")
            if target.is_relative_to(PRODUCT_IMAGES.resolve()):
                process(photo)
            elif not target.is_file():
                raise FileNotFoundError(f"Missing reused product detail image: {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
