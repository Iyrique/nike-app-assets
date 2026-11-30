"""Shared paths and image fingerprints for the asset pipeline."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parents[1]
SOURCES = ROOT / "metadata" / "image_sources.json"
INTEREST_SOURCES = ROOT / "metadata" / "interest_sources.json"
SHOP_SOURCES = ROOT / "metadata" / "shop_sources.json"
INTEREST_CATEGORIES = (
    ("air-max", "Air Max"),
    ("baseball", "Baseball"),
    ("basketball", "Basketball"),
    ("big-and-tall", "Big & Tall"),
    ("cross-training", "Cross-Training"),
    ("dance", "Dance"),
    ("football", "Football"),
    ("golf", "Golf"),
    ("lacrosse", "Lacrosse"),
    ("maternity", "Maternity"),
    ("n7", "N7"),
    ("nike-sportswear", "Nike Sportswear"),
    ("running", "Running"),
    ("skateboarding", "Skateboarding"),
    ("tennis", "Tennis"),
    ("trail-running", "Trail Running"),
    ("training", "Training"),
    ("yoga", "Yoga"),
)
EXPECTED_COUNTS = {
    "running": 10,
    "basketball": 8,
    "training": 10,
    "sneakers": 8,
    "sports-lifestyle": 8,
}


def read_json(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as stream:
        value = json.load(stream)
    if not isinstance(value, dict):
        raise ValueError(f"Expected a JSON object: {path}")
    return value


def write_json(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def image_path(asset_id: str) -> Path:
    return ROOT / "images" / "personalization" / f"{asset_id}.webp"


def interest_image_path(asset_id: str) -> Path:
    return ROOT / "images" / "interests" / f"{asset_id}.webp"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def perceptual_hash(image: Image.Image) -> int:
    """Return a 64-bit difference hash; close values indicate similar images."""
    gray = ImageOps.grayscale(image).resize((9, 8), Image.Resampling.LANCZOS)
    pixels = list(gray.getdata())
    result = 0
    for y in range(8):
        for x in range(8):
            result = (result << 1) | int(pixels[y * 9 + x] > pixels[y * 9 + x + 1])
    return result


def hash_distance(first: int, second: int) -> int:
    return (first ^ second).bit_count()
