<!-- this_file: AGENTS.md -->

# Working on twat-image

Deterministic image tools: geometry, scaling, alpha, color, print separations, deduplication and more. This package is a plugin of [twat](https://github.com/twardoch/twat), registered
under the `twat.plugins` entry point as `image`. It needs Python 3.12 or newer.

## Layout of `src/twat_image/`

- `__main__.py`: The command line.
- `alpha.py`: Grayscale conversion, difference matting and flattening transparency.
- `background.py`: Subject masks from Apple Vision, and what to do with them.
- `color.py`: Contrast normalization, palette remapping and reference colour matching.
- `dpi.py`: Read and set DPI metadata without resampling.
- `files.py`: File handling shared by every verb: input expansion, output naming, safe saving.
- `genai.py`: Image generation and editing via the optional twat-genai public API.
- `geometry.py`: Crop, pad, recanvas, border and quarter images.
- `gray2alpha.py`: Turn brightness into a PNG alpha mask for logos, cutouts and overlays.
- `operations.py`: File metadata and format conversion; re-exports the older function names.
- `optimize.py`: Shrink PNG files with whichever optimizers are installed (pngquant, optipng, pngcrush, oxipng).
- `pixels.py`: Shared pixel conversion and metadata handling for image operations.
- `printing.py`: Line-screen halftones and colour separations.
- `proxy.py`: Edit a small proxy elsewhere, then transfer the change back to the full-size original.
- `psd.py`: Build layered PSD files from images and list the layers of existing ones.
- `scale.py`: Resize images with Pillow, or OpenCV, ImageMagick (Wand) or macOS sips.
- `scanify.py`: Make a clean image look like a scanned page: skew, blur, noise, colour cast, vignette.
- `similarity.py`: Find duplicates, order by visual similarity and rename after matching references.
- `svg.py`: Render SVG files to black-on-transparent PNG with the resvg program.

## Rules

- `dedup`, `sort` and `rename-match` only preview unless given `--apply`.
- AI work belongs in `twat-genai`; `genai.py` is a thin adapter. Apple Vision verbs run on macOS only.
- Results go to stdout, messages to stderr. Keep `--help` and imports offline.
- Use the shared launcher and `twat.common.files`. Never replace a file without `--overwrite`.
- Code and tests must work on Linux, macOS and Windows: name the encoding of text files, and compare paths as `Path` objects.
- Keep credentials, private paths and real provider calls out of code, tests and documentation.

## Check a change

```bash
uvx ruff check --no-fix src tests
uvx ruff format --check src tests
uvx hatch test
```

These are the checks that CI runs on Linux. The host repository's `windows.yml` workflow runs the tests of all
packages on Windows. To test against a host checkout, put its `src` first on `PYTHONPATH`. If Hatch reports
missing `twat` features, its environment is old: run `uvx hatch env prune`.

## Release

The version comes from the Git tag; `__version__.py` is generated. **Pushing a `vX.Y.Z` tag publishes to PyPI**, and
a published version cannot be replaced. Before tagging, move the `[Unreleased]` entries of `CHANGELOG.md` under
the new version. `uvx gitnextver` commits everything in the folder, tags the next patch version and pushes both.
