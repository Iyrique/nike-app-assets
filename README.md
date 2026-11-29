# Nike app assets

Remote media dataset for an educational UIKit + Storyboard Nike Clone. The
`personalization` contains 44 sports photographs prepared as WebP files for a
full-screen mosaic. `interests` contains 18 square photographs for the Interests
Selection list. Product, collection, and banner folders are ready for future
content; their manifests contain no invented items.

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
`imagePath` may be `null` if a suitably licensed image is unavailable. The two
other manifests use version `1` and empty `items` arrays for future datasets.

## Use from UIKit

The repository uses the `master` branch. After publishing changes to
`Iyrique/nike-app-assets`, fetch:

```text
https://raw.githubusercontent.com/Iyrique/nike-app-assets/master/manifests/personalization.json
https://raw.githubusercontent.com/Iyrique/nike-app-assets/master/manifests/interests.json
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
app, provide accessible photo credits from both metadata files.

## Rebuild and validate

Requires Python 3.11+ and Pillow. The metadata is the curated list of source
files; collection reads it and downloads only missing source renditions. Downloads
are cached locally in `.cache/downloads/` and `.cache/interest_downloads/`, both
excluded from Git. Already processed images are skipped on repeat runs.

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
visually similar images using a 64-bit difference hash. It validates both
Personalization and Interests in one run and warns when an Interests
`imagePath` is `null`.

## Publishing

The repository remote is `https://github.com/Iyrique/nike-app-assets.git` and
this checkout tracks `origin/master`. After reviewing and committing changes,
publish them with an authenticated Git client:

```bash
git push origin master
```

No API tokens or credentials belong in this repository.
