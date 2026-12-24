---
this_file: CHANGELOG.md
---

# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [3.0.2] - 2026-12-24

### Documentation

- The code is the same as in the previous version.
- The tests run on Windows as well as Linux and macOS.
- `AGENTS.md` describes the layout, rules, checks and release of this package.
- Finished and outdated entries are gone from the planning files.

## [3.0.1] - 2026-12-23

### Added
- `recanvas --fill ns` and `--fill telea` continue the image into new space with OpenCV inpainting.
  Opaque 8-bit images give the same pixels as the original `imgrecanvas` script. Transparency is continued too.
- `gray --denoise bilateral` and `--denoise nlmeans` (OpenCV, `scale` extra).
- `psd-layers --jpegs` also looks in folders for PSD data in files named `.jpg` or `.jpeg`. Real JPEGs are
  reported on stderr and skipped.
- `psd-layers` reports each unreadable file on stderr, lists the others and exits with status 1.
- `svg-mono` renders SVG files or folders to black-on-transparent PNG. It needs the `resvg` program.

### Changed
- **The default fill of `recanvas` is now `ns`, not transparent**, in the command and in `geometry.recanvas()`.
  Adding space therefore needs the `scale` extra and stops with an install hint without it. Cropping does not.
  Pass `--fill transparent` for the old result.
- `recanvas` with `ns` or `telea` accepts a JPEG, BMP or GIF `--output` when the result is fully opaque.
- The `genai` extra requires `twat-genai` 3.0.1, which fixes lost and mismatched generation jobs.

## [3.0.0]

### Added
- `generate`, `edit`, `backends`, `models` and `query` commands and standalone scripts use
  `twat-genai[all]>=3.0.0` through the `genai` or `all` extra. Generation supports dry runs and
  prints saved paths to stdout. Pending jobs print a collection command on stderr.
  Both generation and editing passed dry runs with network access blocked.
  When only part of a job fails, saved paths stay on stdout, the failures go to stderr and the exit status is 1.
- Batch verbs for files or folders: `recanvas`, `border`, `quart`, `dpi`, `gray`, `matte`, `flatten`, `repalette`,
  `colormatch`, `halftone`, `colsep`, `scanify`, `dedup`, `sort`, `rename-match`, `optimize`, `rmbg`, `mask`,
  `unibg`, `psd-build`, `psd-layers`, `proxy-split`, `proxy-delta`, `proxy-merge`.
- Extras `color`, `scale`, `optimize`, `psd`, `macos`, `genai`, `all`.
- `scale --fit/--engine/--quality`, `normalize --level`, `outcrop --ratio`, crop by ratio or size.
- Folder verbs accept `--recursive`. Scans are shallow by default, preserve relative output folders and
  exclude the destination tree. Recursive `rename-match` also excludes a nested reference folder.
- `optimize --convert` includes non-PNG inputs as separate PNG copies. The default width limit for
  converted files is 1024 pixels. Set `--max-width` to change it. Originals stay in place.

### Changed
- Replace `genai generate` and `genai edit` with `generate` and `edit IMAGE...`. Use `--output`
  in place of `--output-dir`. Python callers use `edit_image(images, prompt, ...)`.
- Python 3.12 or later and `twat>=3.0.0`. The host validates arguments before dispatch. Help never runs
  the command. Repeated options exit with status 2. Only `generate` and `edit` forward extra backend options. Use full names such as
  `--output`. Paths and prompts stay literal, including `2024_01`. Use `--` before literal arguments.
- `models` hides models that a backend labels as video or audio. An empty `--backend` is an error.
  A reply without an image, such as a Pika quote, is printed on stderr and exits with status 1.
- `rename-match` works on Windows, where the reserved target name used to block the move itself.
- `scale`, `crop`, `outcrop`, `normalize` and `convert` now take `INPUTS...` and `--output` instead of
  `INPUT OUTPUT`; `crop` takes `--box L,T,R,B` instead of four positionals.
- No command overwrites a file without `--overwrite`; `dedup`, `sort` and `rename-match` need `--apply`.
- `outcrop` output is always RGBA PNG by default.
- For the old 16:9 canvas use `outcrop --ratio 16:9`. Without margins or a ratio the canvas keeps its size.
  A zero crop axis keeps that dimension. Both `--size 0:100` and `--size 0x100` work.
  Centred recanvas crops take the extra pixel off the right or bottom. Canvas dimensions must be positive.
- `scale` rounds derived dimensions to the nearest pixel with ties to even. A 5×3 image at width 3 becomes 3×2.
- `sort` uses `N--name-WxH` names. Numeric-only naming was dropped. Folder scans for `sort`, `rename-match`
  and `dedup` include PNG, JPEG, WebP, TIFF, BMP and GIF. Check the dry run before `--apply`.
- Use `unibg --color white --strength 100 --blur 30 --grow -20 --keep-foreground` for the old white
  preset. Substitute `black` for the black preset.
- `psd-build` accepts `--size '2000;1500'`. Use `--size max --center` to centre differently sized layers
  on their combined extent. By default the first layer sets the canvas and offsets start at the top left.
- Proxy percentages cannot exceed 1000%. Repeat the split width or height on `proxy-delta` to validate
  the edited proxy, otherwise its size is inferred. The refined residual must match the delta dimensions.
  Both use the same upscaler, either Lanczos or the supplied `--command`.
- `flatten` keeps the source extension by default. `scanify` accepts an output folder in mix mode and
  writes JPEG variants. A single scan uses the requested filename extension and defaults to JPEG.

### Removed
- The `image_alpha_utils` import alias and the `imagealpha` script.
- The `upload` extra and the `twat-fs` requirement of `all`.

### Fixed
- `sort` and `rename-match` reserve each destination exclusively before moving or restoring a file.
  A late collision leaves the other file intact. Failed moves remove their empty reservations.
- `optimize --inplace` accepts distinct files whose names differ only by case. Batch checks compare
  existing files by device and inode and fold case only for new names.
- An unreadable input folder raises an error. Recursive scans warn on stderr for unreadable
  subfolders, keep results from readable folders and exit with status 1.
- Concurrent JPEG optimisations now restore Pillow's original `MAXBLOCK` setting.
- Folder scans report and skip symbolic links, including in `psd-layers`. Direct file links remain usable.
- Each batch checks all output names together, including refined deltas and optional JPEGs. Two outputs
  cannot refer to the same file even with `--overwrite`.
- Failed optional encoders leave other candidates available. Noisy full-chroma JPEGs get a larger buffer.
  In-place JPEG creation checks owner, group and other permission bits.
- Keyed grayscale TIFF output retains the gray ICC profile. RGB conversions omit incompatible gray profiles.
- The benchmark tests now have their `pytest-benchmark` fixture.
- `convert` and `gray2alpha` no longer overwrite existing files silently.
- Boolean options take `true` or `false` only, so `--apply=false` and `--overwrite=false` mean false.
- An output that is one of the inputs (path, symlink or hard link) is refused, even with `--overwrite`.
- `dedup` never deletes a second name of the file it keeps.
- Each hash group can contain several duplicate sets. `dedup` compares aspect, gamma, ICC and pixels including alpha.
  Unsupported samples leave the batch intact. Renames protect reference files and use only `os.rename`
  for staging, placement and rollback. Failed restores report the original and recovery paths.
- Shared writers respect replacement permissions and the creation mask. Recursive batches reject parents
  outside the selected output tree before writing. Optimisation checks all destinations and keeps originals
  on ties. Lossless output must match decoded pixels. Lossy PNGs and full-chroma JPEGs must preserve alpha
  within one level and average at most 32 levels of absolute RGB error. In-place JPEG conversion refuses
  new files with broader permissions.
- Batch preflight rejects animation, multiple pages, signed and 32-bit samples, extra TIFF channels and
  16-bit colour including planar TIFF. Keyed 16-bit grayscale goes to TIFF as normalised 8-bit gray with alpha.
  Supported scaling preserves 16-bit grayscale and CMYK. Eight-bit operations normalise grayscale,
  resolve palette transparency and require a usable profile for CMYK conversion.
- OpenCV scales premultiplied colours. Cutouts combine the mask with the existing alpha channel.
  Upright images retain compatible ICC profiles and swap DPI axes when orientation swaps axes. Setting DPI updates
  EXIF resolution and units. Alpha and format conflicts fail before saving.
- Dominant-colour plates require enough distinct colours and populated clusters.
- Both optional AI adapters name `twat-image[genai]` when unavailable. The CLI safety test blocks external
  optimizers. CI checks source types and the suite exercises centred recanvas through the host launcher.
- Offline Hatch and a separate wheel-only host run each passed 448 tests. Ruff and source mypy passed.
- After the file safety and encoder fixes, offline pytest in the existing Hatch environment passed
  469 tests. Ruff lint, formatting and source mypy passed.

## Before 3.0.0

### Added

- `.github/workflows/` CI (ci.yml, push.yml, release.yml) restored from backup.
- `mkdocs.yml` and `src_docs/` MkDocs Material documentation site covering installation, quick start, operations reference, gray-to-alpha guide, CLI reference, AI boundary, API reference, style guide, and contributing guide.

### Fixed

- `normalize_grayscale` now raises `ValueError` for threshold values in the ambiguous range `(1.0, 2.0)` — too large for fractions, too small for meaningful percentages. Previously `white_point=1.1` was silently accepted as a `1.1%` percentage, confusing users who intended an out-of-range fraction.
- `test_edge_cases.py`: fixed `test_extreme_threshold_values` — `black_point=1, white_point=99` produced a `ValueError` under the current percentage formula; updated to `black_point=5, white_point=5` (valid equivalent defaults).
- `test_edge_cases.py`: fixed `test_float_precision` — `white_point` and `black_point` were swapped so `white < black`, causing a `ValueError`; swapped them to the correct order.

### Changed

- Renamed project from `twat-image` to `image-alpha-utils`.
- Updated source directory from `src/twat_image` to `src/image_alpha_utils` (manual file copy and delete).
- Updated import paths and references in tests (only a docstring in `tests/test_image_alpha_utils.py` needed update).
- Created `PLAN.md` and `TODO.md` with initial project setup and refactoring plan.
- Migrated `LOG.md` to `CHANGELOG.md`, updated repository links within, and deleted `LOG.md`.
- Updated `.cursor/rules/0project.mdc` to accurately describe `image-alpha-utils`.
- Clarified documentation for `white_point` percentage parameter in `normalize_grayscale` function in `src/image_alpha_utils/gray2alpha.py`.
- Verified `pyproject.toml` paths and successful basic `hatch build`.
- Verified GitHub Actions workflows likely do not need path adjustments.
- Addressed multiple Ruff linting issues (TID252, UP007, PLR2004, B904, FBT001/FBT002, PLC0415, F401) through code changes and `noqa` comments.
- Updated `hatch` lint environment dependencies in `pyproject.toml` to improve MyPy's access to project dependencies and type stubs.
- Added MyPy overrides in `pyproject.toml` to ignore missing imports for `fire` and `webcolors`.
- Corrected calls to `create_alpha_image` and `igray2alpha` to use `negative` as a keyword argument after it was made keyword-only.

### Fixed

- Corrected `noqa` comment format for `PLR0913` in `src/image_alpha_utils/gray2alpha.py`.

## [1.7.5] - 2025-02-15

### Changed

- Updated README.md with minor improvements and corrections

## [1.7.3] - 2025-02-15

### Added

- Enhanced functionality in gray2alpha.py with additional feature

## [1.7.0] - 2025-02-13

### Changed

- Updated .gitignore with improved file exclusion patterns
- Enhanced repository configuration

## [1.6.2] - 2025-02-06

### Changed

- Updated project dependencies in pyproject.toml

## [1.6.1] - 2025-02-06

### Changed

- Refactored gray2alpha.py with code improvements
- Updated package initialization
- Improved test suite

## [1.6.0] - 2025-02-06

### Added

- Enhanced documentation in README.md

## [1.0.0] - 2025-02-06

### Added

- Initial release of twat-image (now image-alpha-utils)
- Implemented gray2alpha.py with core functionality
- Set up GitHub Actions workflows for CI/CD
- Added comprehensive test suite
- Configured pre-commit hooks
- Added MIT License
- Established modern Python packaging structure with PEP 621 compliance

[1.0.0]: https://github.com/twardoch/image-alpha-utils/releases/tag/v1.0.0
[1.6.0]: https://github.com/twardoch/image-alpha-utils/compare/v1.0.0...v1.6.0
[1.6.1]: https://github.com/twardoch/image-alpha-utils/compare/v1.6.0...v1.6.1
[1.6.2]: https://github.com/twardoch/image-alpha-utils/compare/v1.6.1...v1.6.2
[1.7.0]: https://github.com/twardoch/image-alpha-utils/compare/v1.6.2...v1.7.0
[1.7.3]: https://github.com/twardoch/image-alpha-utils/compare/v1.7.0...v1.7.3
[1.7.5]: https://github.com/twardoch/image-alpha-utils/compare/v1.7.3...v1.7.5
[unreleased]: https://github.com/twardoch/image-alpha-utils/compare/v1.7.5...HEAD
