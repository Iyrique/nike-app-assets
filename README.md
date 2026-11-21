# Nike app assets

Remote media dataset for an educational UIKit + Storyboard Nike Clone. The
`personalization` collection contains 44 real sports photographs, prepared as
WebP files for a full-screen mosaic. Product, collection, and banner folders
are ready for future content; their manifests contain no invented items.

## Contents

| Category | Images |
| --- | ---: |
| Running | 10 |
| Basketball | 8 |
| Training / Fitness | 10 |
| Sneakers | 8 |
| Sports Lifestyle | 8 |

The image files are at `images/personalization/`. Each image has a unique ID,
relative path, category, tile size, position, and true width-to-height ratio in
`manifests/personalization.json`. The two other manifests use the same format
version (`1`) and empty `items` arrays for future datasets.

## Use from UIKit

After publishing this repository as `OWNER/nike-app-assets` on GitHub, fetch:

```text
https://raw.githubusercontent.com/OWNER/nike-app-assets/main/manifests/personalization.json
https://raw.githubusercontent.com/OWNER/nike-app-assets/main/images/personalization/running-01.webp
```

Replace `OWNER` with the GitHub account or organization that owns the repository.
Relative `path` values in the manifest are appended to the same base URL. The
example below uses `URLSession`, `Codable`, and `UIImage`:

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
        "https://raw.githubusercontent.com/OWNER/nike-app-assets/main/")!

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

## Photo sources and licenses

All 44 files were located through the official Wikimedia Commons API. The
Commons upload server rate-limited full-resolution originals, so the dataset
uses official Commons image renditions returned by that API at 1200 px width
(often taller for portraits). Every file's Commons page, full-resolution URL,
actual rendition download URL, author, license, and category
are recorded in [`metadata/image_sources.json`](metadata/image_sources.json).
The complete, human-readable credits are in [`ATTRIBUTION.md`](ATTRIBUTION.md).

The dataset includes CC0, CC BY, and CC BY-SA photos. CC0 does not require
attribution. CC BY and CC BY-SA require author credit, a source and license
link, and an indication of changes. CC BY-SA additionally requires adaptations
to be shared under its ShareAlike terms. The WebP files were resized to a
maximum side of 1200 px, converted at quality 82, and stripped of EXIF. The
repository's MIT `LICENSE` covers original scripts and configuration only;
each photograph keeps its own license. When integrating these assets into an
app, provide accessible photo credits from `metadata/image_sources.json`.

## Rebuild and validate

Requires Python 3.11+ and Pillow. The metadata is the curated list of source
files; collection reads it and downloads only missing source renditions. Downloads
are cached locally in `.cache/downloads/` and excluded from Git. Already
processed images are skipped on repeat runs.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python scripts/collect_images.py
python scripts/process_images.py
python scripts/generate_manifests.py
python scripts/validate_assets.py
```

Set `NIKE_ASSETS_USER_AGENT` to a descriptive user agent with your contact
address when running the collector against Wikimedia Commons. Network calls
use timeouts, limited retries, and at most two concurrent downloads by
default. Validation checks JSON, IDs, metadata, image decoding and dimensions,
relative paths, category counts, SHA-256 duplicates, and visually similar
images using a 64-bit difference hash.

## Publishing

The initial repository is prepared locally on the `main` branch. Publication
is a separate step. With an authenticated GitHub CLI, run:

```bash
gh repo create nike-app-assets --public --source=. --remote=origin
git push -u origin main
```

The repository name and `OWNER` in the example URLs must match the account
used at publication. No API tokens or credentials belong in this repository.
