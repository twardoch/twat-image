---
this_file: README.md
---

# twat-image

[![CI](https://github.com/twardoch/twat-image/actions/workflows/push.yml/badge.svg)](https://github.com/twardoch/twat-image/actions/workflows/push.yml)
[![PyPI](https://img.shields.io/pypi/v/twat-image)](https://pypi.org/project/twat-image/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

Deterministic image tools from one command: crop, scale, recolour, separate, deduplicate, optimize. The image
plugin of the `twat` ecosystem. AI generation and editing are delegated to `twat_genai`.

## Install

```bash
pip install twat-image            # core: Pillow, NumPy, twat 3
pip install "twat-image[all]"     # every extra
```

Python 3.12 or later.

## CLI

```bash
twat-image crop photos/ --ratio 1:1 --output square/
twat-image scale photo.jpg --fit 2000
twat-image dedup 2024_01 --apply=false  # preview deletions
twat-image gray2alpha logo.jpg logo.png --color black
```

### Common options

Use full option names such as `--output`. Only help has a short form (`-h`). Help and repeated options
stop before execution. Only `generate` and `edit` accept extra backend options. Paths such as `2024_01` keep their spelling.

Batch verbs take files or folders. Without `--output` the result goes next to each input with a tag in its name
(`photo-crop.jpg`). `--output` is a file name for a single input, otherwise a folder. Nothing is overwritten unless
you pass `--overwrite`. `dedup`, `sort` and `rename-match` change nothing until you pass `--apply`. An input is never used as an output, even with `--overwrite`
(`optimize --inplace` is the one way to rewrite originals).

Folder scans are shallow. Pass `--recursive` to include subfolders. Scans skip symbolic links to files
and folders and report them on stderr. You can name a file link directly. With `optimize --inplace`,
rewriting a PNG through that link changes its target. An output folder keeps the relative paths and
is excluded from discovery. Animated and multi-page inputs stop the batch before any output is written.
For alpha output choose PNG, WebP or TIFF. `gray2alpha` always writes PNG.

`dedup` keeps the largest file by byte count. A hash match only starts a comparison. The aspect ratio,
gamma and ICC profile must match, and each decoded RGBA channel must agree within one level at the kept size.
Uncertain matches stay on disk. Review the dry run before using `--apply`.
`sort` and `rename-match` stage each file under its original name in a temporary folder beside it.
If a move fails, they undo moves in reverse order and report both paths for any file they cannot restore.

`optimize --convert` writes separate PNG copies of non-PNG inputs, limiting their width to 1024 pixels
unless you set `--max-width`. It cannot be combined with `--inplace` or `--jpeg`. With `--jpeg --inplace`,
a smaller opaque JPEG replaces the original PNG and the PNG is deleted. The command checks all potential
JPEG names for collisions before writing. If an optional encoder fails, the command reports the failure
on stderr and compares the remaining candidates. Lossy output must stay within one alpha level per pixel
and a mean absolute RGB error of 32 on the 0–255 scale. In-place conversion refuses to create a JPEG
with broader permissions than the PNG. Use a stricter umask if needed.

`recanvas` fills new space by inpainting with OpenCV: `--fill ns` (Navier-Stokes, the default) or `telea`.
This needs the `scale` extra. Without it the command stops with an install hint, unless it only crops.
`--fill transparent` and `--fill COLOR` work in the core install.

`svg-mono` puts the drawing on white, then makes everything darker than mid-gray solid black and the rest
transparent. Give `--width`, `--height`, or both to fit the drawing inside that size.

### Commands

| Command | What it does | Main options |
|---|---|---|
| `info FILE` | size, mode, format, fingerprint | |
| `convert` | change format | `--fmt webp` |
| `scale` | resize | `--width --height --factor --fit`, `--engine pillow\|opencv\|wand\|sips`, `--quality` |
| `dpi` | report or set DPI | `--set 300` |
| `crop` | centred or exact crop, zero keeps that axis | `--ratio 16:9`, `--size 800x600`, `--size 0:100`, `--box L,T,R,B` |
| `outcrop` | grow the canvas | `--left --top --right --bottom`, `--ratio`, `--fill` |
| `recanvas` | set canvas size, no resampling; new space continues the image | `--width --height --center`, `--fill ns\|telea\|transparent\|COLOR` |
| `border` | border inside the edges | `--thickness --color` |
| `quart` | cut into four quarters | |
| `gray2alpha IN OUT` | alpha mask from brightness (`IN` may be a folder, `-` is stdin) | `--color --white-point --black-point --negative` |
| `gray` | grayscale, optionally as alpha mask | `--contrast`, `--denoise median\|gaussian\|bilateral\|nlmeans`, `--alpha --color` |
| `matte WHITE BLACK` | alpha from the same subject on white and on black | |
| `flatten` | remove transparency | `--color` |
| `normalize` | auto-contrast | `--level 1\|2\|3`, `--equalize` |
| `repalette` | recolour with a palette | `--colors rrggbb-rrggbb-rrggbb`, `--method fast\|interp\|dither\|smooth\|lum_fast\|lum_interp` |
| `colormatch` | take the colours of another image | `--reference FILE` |
| `halftone` | line screen | `--angle --interval --max-thickness --wave-height --invert` |
| `colsep` | colour separations | `--mode rgb\|cmyk\|dom\|sep`, `--colors`, `--num`, `--gray --alpha --alphaneg` |
| `scanify` | make it look scanned | `--mix N --seed --rotation --blur --noise` |
| `dedup` | delete visual duplicates, keep the largest | `--apply` |
| `sort FOLDER` | rename in order of visual similarity | `--apply` |
| `rename-match FOLDER REFERENCE` | rename after the closest reference image | `--apply` |
| `optimize` | shrink PNGs or convert to PNG | `--convert --level --quality --jpeg --max-width --inplace --dry-run` |
| `rmbg` / `mask` / `unibg` | remove background, save mask, even out background (macOS 14+) | `--grow --blur --color --strength` |
| `psd-build IMAGE[,opacity,x,y] ...` | layered PSD, bottom layer first | `--size first\|min\|max\|WxH`, `--center` |
| `psd-layers` | list PSD layers | `--contains TEXT`, `--jpegs` also scans for PSDs named `.jpg` |
| `svg-mono` | SVG to black-on-transparent PNG (needs [resvg](https://github.com/linebender/resvg)) | `--width --height` |
| `proxy-split` | make a small proxy | `--width 25%` |
| `proxy-delta ORIGINAL EDITED` | what changed on the proxy | `--refine`, repeat split `--width` or `--height` to check the edited size |
| `proxy-merge ORIGINAL DELTA` | apply the change at full size | `--refined`, `--command "tool %i %o"` |
| `generate` / `edit IMAGE...` | create or edit images | `--prompt --backend --model --output --dry-run` |
| `backends` / `models BACKEND` | list image backends or model IDs | |
| `query BACKEND JOB_ID` | check once and save finished images | `--output --overwrite` |

Every command also exists as `twat-image-<command>`.

### Extras

| Extra | Needed for |
|---|---|
| `color` | `repalette --method fast\|interp`, `colormatch`, `colsep --mode dom` |
| `scale` | `recanvas` when it adds space with `--fill ns` (default) or `telea`, `gray --denoise bilateral\|nlmeans`, `scale --engine opencv\|wand` (Wand also needs ImageMagick) |
| `optimize` | `optimize` without external binaries (`pngquant`, `optipng`, `pngcrush` are used when installed) |
| `psd` | `psd-build`, `psd-layers` |
| `macos` | `rmbg`, `mask`, `unibg` |
| `genai` | `generate`, `edit`, `backends`, `models`, `query` |
| `all` | all of the above |

## Python API

```python
from PIL import Image
from twat_image import igray2alpha, scale_image
from twat_image.color import parse_palette, repalette

image = Image.open("logo.png")
igray2alpha(image, color="black").save("logo-alpha.png")
scale_image(image, width=512).save("logo-512.png")
repalette(image, parse_palette("102030-d04020-f0e0c0")).save("logo-3c.png")
```

Each command lives in a module of the same theme: `geometry`, `scale`, `dpi`, `alpha`, `color`, `printing`,
`scanify`, `similarity`, `optimize`, `background`, `psd`, `svg`, `proxy`.

## Generate and edit images

Install `twat-image[genai]` and choose an image backend. The default is `TWAT_IMAGE_BACKEND` or
`gemini`. An explicit `--backend` takes precedence. Configure credentials as described by `twat-genai`.

```bash
twat-image backends
twat-image models gemini
twat-image generate --prompt "fog over a lake" --output lake.png --dry-run
twat-image edit lake.png light.jpg --prompt "match the lighting" --relight=true --output dawn.png --dry-run
```

`--dry-run` validates the request and previews the prompt and common options. It omits input URLs
and custom option values. Remove it to submit a job, which can cost credits. Each edit input is a
separate path or URL. Use `--negative-prompt`, `--size`, `--ratio`, `--seed` and `--n` where supported.
Extra options such as `--relight` pass through to the backend.

Saved paths and listings go to stdout, one per line. Previews and diagnostics go to stderr.
If a job is still running and no files were saved, the command exits with status 1. Run the
printed command with the full job ID to check again without resubmitting.

```bash
twat-image query fal 't2i:fal-ai/flux-lora/REQUEST_ID' --output results/
```

In Python, `twat_image.generate_image(prompt, **params)` and `twat_image.edit_image(images, prompt, **params)`
return the `twat_genai` result with `files` and any `job_id`.

## Development

```bash
uvx hatch test
```
