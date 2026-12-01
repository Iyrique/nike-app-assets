# Nike app assets

Remote media dataset for an educational UIKit + Storyboard Nike Clone. The
`personalization` contains 44 sports photographs prepared as WebP files for a
full-screen mosaic. `interests` contains 18 square photographs for the Interests
Selection list. `shop` contains three data-driven tabs, 15 featured cards, and
27 wide banners. The Men tab links to two six-item product catalogs. The legacy
`products.json` and `collections.json` manifests remain empty.

## Contents

| Category | Images |
| --- | ---: |
| Running | 10 |
| Basketball | 8 |
| Training / Fitness | 10 |
| Sneakers | 8 |
| Sports Lifestyle | 8 |

The mosaic files are at `images/personalization/`. Each image has a unique ID,
relative path, category, tile size, position, and true width-to-height ratio in
`manifests/personalization.json`. The 18 Interests files are at
`images/interests/`; `manifests/interests.json` lists their stable IDs, English
names, relative `imagePath` values, and alphabetical `position` values from 0.
`imagePath` may be `null` if a suitably licensed image is unavailable. The
legacy `products` and `collections` manifests use version `1` and empty `items`
arrays.

Shop photographs live under `images/shop/{category}/featured/` and
`images/shop/{category}/banners/`. The Shop manifest and source catalog are
`manifests/shop.json` and `metadata/shop_sources.json`; readable credits are in
[`SHOP_ATTRIBUTION.md`](SHOP_ATTRIBUTION.md). Shop is a collection browser;
its Men Best Sellers and Shoes items link to separate product catalogs.

The catalogs are `manifests/catalogs/best-sellers.json` and
`manifests/catalogs/shoes.json`. Each has a `version`, unique `id`, `title`,
`defaultCategory`, ordered filter `categories`, and six ordered `products`.
Product records have an ID, name, description, `categoryIds`, relative
`imagePath`, USD price, color count, stock flag, and position. `all` is a
virtual filter: show every product without listing `all` in `categoryIds`.
Prices, stock flags, and the Best Sellers grouping are sample data for the
educational app, not live Nike inventory or rankings. Color counts for products
without details are also samples. A product with `detailsPath` has a detail
manifest under `manifests/products/`; its `colorsCount` equals the number of
prepared variants. The Air Max 90 is currently the only detailed product,
linked from both catalogs. Black has two gallery frames from one licensed
photograph: a full-shoe product WebP and an existing, more tightly cropped Shop
WebP. The second frame demonstrates gallery paging without adding a duplicate
file. Infrared has one separate licensed photograph.
Product photo credits and licenses are in
[`PRODUCT_ATTRIBUTION.md`](PRODUCT_ATTRIBUTION.md) and
`metadata/product_sources.json`.

## Use from UIKit

The repository uses the `master` branch. After publishing changes to
`Iyrique/nike-app-assets`, fetch:

```text
https://raw.githubusercontent.com/Iyrique/nike-app-assets/master/manifests/personalization.json
https://raw.githubusercontent.com/Iyrique/nike-app-assets/master/manifests/interests.json
https://raw.githubusercontent.com/Iyrique/nike-app-assets/master/manifests/shop.json
https://raw.githubusercontent.com/Iyrique/nike-app-assets/master/manifests/catalogs/best-sellers.json
https://raw.githubusercontent.com/Iyrique/nike-app-assets/master/manifests/catalogs/shoes.json
https://raw.githubusercontent.com/Iyrique/nike-app-assets/master/manifests/products/nike-air-max-90.json
https://raw.githubusercontent.com/Iyrique/nike-app-assets/master/images/interests/air-max.webp
```

Relative `path` and `imagePath` values are appended to the same repository base
URL. The Personalization example below uses `URLSession`, `Codable`, and
`UIImage`:

```swift
import UIKit

struct MosaicManifest: Decodable {
    let version: Int
    let collection: String
    let layout: String
    let images: [MosaicImage]
}

struct MosaicImage: Decodable {
    let id: String
    let path: String
    let category: String
    let tile: String
    let position: Int
    let aspectRatio: Double
}

enum AssetLoader {
    static let baseURL = URL(string:
        "https://raw.githubusercontent.com/Iyrique/nike-app-assets/master/")!

    static func loadManifest(completion: @escaping (Result<MosaicManifest, Error>) -> Void) {
        let url = baseURL.appendingPathComponent("manifests/personalization.json")
        URLSession.shared.dataTask(with: url) { data, _, error in
            let result: Result<MosaicManifest, Error>
            do {
                if let error = error { throw error }
                guard let data = data else { throw URLError(.badServerResponse) }
                result = .success(try JSONDecoder().decode(MosaicManifest.self, from: data))
            } catch {
                result = .failure(error)
            }
            DispatchQueue.main.async { completion(result) }
        }.resume()
    }

    static func loadImage(_ item: MosaicImage,
                          completion: @escaping (Result<UIImage, Error>) -> Void) {
        let url = baseURL.appendingPathComponent(item.path)
        URLSession.shared.dataTask(with: url) { data, _, error in
            let result: Result<UIImage, Error>
            if let error = error {
                result = .failure(error)
            } else if let data = data, let image = UIImage(data: data) {
                result = .success(image)
            } else {
                result = .failure(URLError(.cannotDecodeContentData))
            }
            DispatchQueue.main.async { completion(result) }
        }.resume()
    }
}
```

Use `position` as the collection-view order, `tile` to choose the mosaic cell
size, and `aspectRatio` to preserve each image's proportions. Cache decoded
images while cells are reused. Test WebP decoding on the app's minimum iOS
version; older targets may need a WebP decoder.

For Interests Selection, decode the new manifest separately. Its paths remain
relative so the existing asset loader can form image URLs from the same base:

```swift
struct InterestsManifest: Codable {
    let version: Int
    let collection: String
    let categories: [InterestCategory]
}

struct InterestCategory: Codable {
    let id: String
    let name: String
    let imagePath: String?
    let position: Int
}

func loadInterests() async throws -> [InterestCategory] {
    let url = AssetLoader.baseURL
        .appendingPathComponent("manifests/interests.json")
    let (data, _) = try await URLSession.shared.data(from: url)
    let manifest = try JSONDecoder().decode(InterestsManifest.self, from: data)
    return manifest.categories.sorted { $0.position < $1.position }
}

func imageURL(for category: InterestCategory) -> URL? {
    category.imagePath.map { AssetLoader.baseURL.appendingPathComponent($0) }
}
```

Keep selection state in the app. The repository stores only display resources.
Apply the circular image mask in UIKit; the WebP files are square and unmasked.

### Shop manifest and UIKit integration

`shop.json` has `version: 1`, `collection: "shop"`, a `defaultCategory` ID, and
an ordered `categories` array. Each category has an ID, display name,
`position`, and ordered `sections`. A section has an ID, optional `title`,
`type`, `position`, and ordered `items`. An item has a stable kebab-case ID,
title, nullable relative `imagePath`, position, and optional `catalogPath`.
The supported section types are `carousel` for horizontally scrolling featured
cards and `banners` for a vertical list of wide photographs. The current categories are Men, Women, and
Kids; both their order and labels come from JSON. The app should sort by
`position` at every level and use `defaultCategory` to select the initial tab.

Featured images are 800 × 1000 px (4:5); banners are 1200 × 400 px (3:1).
Both are RGB WebP at quality 85 without EXIF. The images contain no labels,
buttons, overlays, or rounded corners. Keep layout, white text treatment,
search control, cell dimensions, and interaction styling in UIKit/Storyboard.
An item with `imagePath: null` remains in the UI data and needs an app-defined
placeholder. Use the same repository base URL shown above for non-null paths.

These models decode the full Shop manifest without category-specific Swift
properties:

```swift
import Foundation

struct ShopManifest: Codable {
    let version: Int
    let collection: String
    let defaultCategory: String
    let categories: [ShopCategory]
}

struct ShopCategory: Codable {
    let id: String
    let name: String
    let position: Int
    let sections: [ShopSection]
}

struct ShopSection: Codable {
    let id: String
    let title: String?
    let type: String
    let position: Int
    let items: [ShopItem]
}

struct ShopItem: Codable {
    let id: String
    let title: String
    let imagePath: String?
    let position: Int
    let catalogPath: String?
}
```

Render the categories and sections by iterating the decoded arrays. Dispatch
on `section.type` (`carousel` or `banners`) and handle an unknown type as an
unsupported section. Adding a category, section, or item to the JSON then
needs no new hard-coded category branch in the app.

For an item with `catalogPath`, append that relative path to the same base URL
and decode the catalog manifest separately. Older decoders without this optional
field continue to decode `shop.json` because its existing fields are unchanged.

A catalog product may have a `detailsPath`. Append it to the same base URL to
load a product detail manifest with `version`, `id`, `name`, `defaultVariant`,
and `variants`. Each variant has a stable `id`, display `name`,
`previewImagePath`, and ordered `images` array. Use `defaultVariant` to select
the initial variant; the variant IDs, image counts, and gallery paths all come
from JSON. Both `previewImagePath` and each `images` entry are repository-relative
WebP paths. The catalog `imagePath` matches the default variant's preview.
An optional `detailsPath` lets existing catalog decoders continue to read
products without a detail card. Once the app implements this generic detail
schema, more product details can be added without product-specific Swift code.

## Photo sources and licenses

All 44 files were located through the official Wikimedia Commons API. The
Commons upload server rate-limited full-resolution originals, so the dataset
uses official Commons image renditions returned by that API at 1200 px width
(often taller for portraits). Every file's Commons page, full-resolution URL,
actual rendition download URL, author, license, and category
are recorded in [`metadata/image_sources.json`](metadata/image_sources.json).
The complete, human-readable credits are in [`ATTRIBUTION.md`](ATTRIBUTION.md).
The Interests sources, original and rendition URLs, authors, licenses, crop
settings, and representation notes are in
[`metadata/interest_sources.json`](metadata/interest_sources.json); their readable
credits are in [`INTERESTS_ATTRIBUTION.md`](INTERESTS_ATTRIBUTION.md).
Shop source records in [`metadata/shop_sources.json`](metadata/shop_sources.json)
include each item's category/section/ID, source page, original and processed
image paths, download URL, author, license, original/input/final resolutions,
crop focus, reuse source (if any), and exact or neutral thematic representation.
The Shop credits are in [`SHOP_ATTRIBUTION.md`](SHOP_ATTRIBUTION.md). Labels such
as Best Sellers, New & Featured, and Sale do not assert actual rankings,
release dates, or discounts; those images are marked neutral in metadata.

Air Max is represented by a photographed Air Max Dn. The Nike Sportswear cap
is catalogued by Museum Rotterdam with a Nike/Sportswear label. The Big & Tall
and Maternity photos are neutral sportswear representations. N7 uses a neutral
portrait of Alissa Pili, whom [Nike identifies as the face of its N7 Holiday
2024 campaign](https://about.nike.com/en/newsroom/releases/nike-n7-holiday-2024-collection);
the portrait does not show an N7 product. All 18 Interests categories currently
have images.

The dataset includes CC0, CC BY, and CC BY-SA photos. CC0 does not require
attribution. CC BY and CC BY-SA require author credit, a source and license
link, and an indication of changes. CC BY-SA additionally requires adaptations
to be shared under its ShareAlike terms. The WebP files were resized to a
maximum side of 1200 px, converted at quality 82, and stripped of EXIF. The
Interests images were additionally cropped to squares, resized to 512 × 512 px,
and encoded at quality 85 without EXIF. The
repository's MIT `LICENSE` covers original scripts and configuration only;
each photograph keeps its own license. When integrating these assets into an
app, provide accessible photo credits from all four source metadata files.

## Rebuild and validate

Requires Python 3.11+ and Pillow. The metadata is the curated list of source
files; collection reads it and downloads only missing source renditions. Downloads
are cached locally in `.cache/downloads/`, `.cache/interest_downloads/`,
`.cache/shop_downloads/`, and `.cache/product_downloads/`, all excluded from
Git. Already processed images are skipped on repeat runs.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python scripts/collect_images.py
python scripts/process_images.py
python scripts/generate_manifests.py
python scripts/collect_interests.py
python scripts/process_interests.py
python scripts/generate_interests_manifest.py
python scripts/collect_shop_assets.py
python scripts/process_shop.py
python scripts/generate_shop_manifest.py
python scripts/process_product_details.py
python scripts/generate_product_details.py
python scripts/validate_assets.py
```

Set `NIKE_ASSETS_USER_AGENT` to a descriptive user agent with your contact
address when running the collector against Wikimedia Commons. Network calls
use timeouts, limited retries, and at most two concurrent downloads by
default. Already processed Interests files are skipped. To add a category, add
its ID and name to `INTEREST_CATEGORIES` in `scripts/common.py`, add a sourced
record to `metadata/interest_sources.json`, then rerun the Interests scripts.
Validation checks JSON, IDs, order, metadata and licenses, image decoding and
dimensions, safe relative paths, category counts, SHA-256 duplicates, and
visually similar images using a 64-bit difference hash. It validates
Personalization, Interests, and Shop in one run and warns for any null
`imagePath` in Interests or Shop. The Shop checks also require all 42 planned
items, valid section types, a valid default category, and exact image ratios.
The catalog checks verify both Men `catalogPath` links, six products per catalog,
unique IDs, virtual `all` filters, category membership, product fields, WebP
files, shared product consistency, and photo source credits. Detail checks
verify every `detailsPath`, product ID and name, declared catalog membership,
unique variant IDs, a present `defaultVariant`, all preview/gallery images,
WebP format and 800 × 1000 px dimensions, no duplicate gallery paths or files,
photo credits, and `colorsCount` against the prepared variants.

To add a detail card, add a `details` object to its record in
`metadata/product_sources.json` with `catalogs`, `defaultVariant`, and
`variants`. Put licensed source records for any new gallery files in that
record's optional `galleryImages` array; reuse the catalog image path when
possible. Run `scripts/process_product_details.py` to download missing sources
and fit new photographs as 800 × 1000 px RGB WebP on a neutral canvas without
stretching or cropping the shoe. An optional `processing.cropBox` trims only
background around the product. Then run `scripts/generate_product_details.py`.
Add the generated relative `detailsPath`
to the product in each listed catalog and set its `colorsCount` to the number
of variants. The generator also refreshes `PRODUCT_ATTRIBUTION.md`; the
validator catches missing catalog links, images, credits, and count mismatches.

To add a Shop category, add an ordered category and its sections/items to the
`categories` array in `metadata/shop_sources.json`, then add one source record
to its `images` array for each photographed item. Use a unique kebab-case ID
within each parent, set sequential positions from zero, and supply a Commons
file page, author, verifiable license, original and rendition URLs, dimensions,
representation note, and crop parameters. The same procedure adds a card to
`featured` (`carousel`) or a banner to `collections` (`banners`). Additional
sections may use either supported type. Optional `catalogPath` values belong in
the corresponding source item so regeneration preserves them. If no permissible
photograph is available, omit its source record and the generator will emit
`imagePath: null` with a warning. Run the three Shop scripts above and then
the validator. Existing outputs are reused. When replacing an existing item's
source, remove its processed WebP first; a changed download URL then receives
a new cache directory. No API credentials are required.

## Publishing

The repository remote is `https://github.com/Iyrique/nike-app-assets.git` and
this checkout tracks `origin/master`. After reviewing and committing changes,
publish them with an authenticated Git client:

```bash
git push origin master
```

No API tokens or credentials belong in this repository.
