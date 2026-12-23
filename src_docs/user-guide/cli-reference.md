---
this_file: src_docs/user-guide/cli-reference.md
---

# CLI Reference

`twat-image <command> [inputs] [options]`. Add `--help` after a command for its options.

## Common options

Batch verbs take files or folders. Without `--output` the result goes next to each input with a tag in its name
(`photo-crop.jpg`). `--output` is a file name for a single input, otherwise a folder. Nothing is overwritten unless
you pass `--overwrite`. `dedup`, `sort` and `rename-match` change nothing until you pass `--apply`. An input is never used as an output, even with `--overwrite`
(`optimize --inplace` is the one way to rewrite originals).

## Commands

| Command | What it does | Main options |
|---|---|---|
| `info FILE` | size, mode, format, fingerprint | |
| `convert` | change format | `--fmt webp` |
| `scale` | resize | `--width --height --factor --fit`, `--engine pillow\|opencv\|wand\|sips`, `--quality` |
| `dpi` | report or set DPI | `--set 300` |
| `crop` | centred or exact crop; default is the nearest standard ratio | `--ratio 16:9`, `--size 800x600`, `--box L,T,R,B` |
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
| `optimize` | shrink PNGs | `--level --quality --jpeg --max-width --inplace --dry-run` |
| `rmbg` / `mask` / `unibg` | remove background, save mask, even out background (macOS 14+) | `--grow --blur --color --strength` |
| `psd-build IMAGE[,opacity,x,y] ...` | layered PSD, bottom layer first | `--size first\|min\|max\|WxH`, `--center` |
| `psd-layers` | list PSD layers | `--contains TEXT`, `--jpegs` also scans for PSDs named `.jpg` |
| `svg-mono` | SVG to black-on-transparent PNG (needs [resvg](https://github.com/linebender/resvg)) | `--width --height` |
| `proxy-split` | make a small proxy | `--width 25%` |
| `proxy-delta ORIGINAL EDITED` | what changed on the proxy | `--refine` |
| `proxy-merge ORIGINAL DELTA` | apply the change at full size | `--refined`, `--command "tool %i %o"` |
| `genai generate\|edit` | hand over to `twat-genai` | `--output-dir` |

Every command also exists as `twat-image-<command>`.

## Extras

| Extra | Needed for |
|---|---|
| `color` | `repalette --method fast\|interp`, `colormatch`, `colsep --mode dom` |
| `scale` | `recanvas` when it adds space with `--fill ns` (default) or `telea`, `gray --denoise bilateral\|nlmeans`, `scale --engine opencv\|wand` (Wand also needs ImageMagick) |
| `optimize` | `optimize` without external binaries (`pngquant`, `optipng`, `pngcrush` are used when installed) |
| `psd` | `psd-build`, `psd-layers` |
| `macos` | `rmbg`, `mask`, `unibg` |
| `genai` | `genai generate`, `genai edit` |
| `all` | all of the above |
