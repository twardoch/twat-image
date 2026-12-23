---
this_file: src_docs/getting-started/installation.md
---

# Installation

## Requirements

- Python 3.12 or later
- [Pillow](https://pillow.readthedocs.io/) (installed automatically)
- [NumPy](https://numpy.org/) (installed automatically)

## From PyPI

```bash
pip install twat-image
```

Or with [uv](https://github.com/astral-sh/uv):

```bash
uv add twat-image
```

## Optional extras

```bash
pip install "twat-image[color]"     # palette remapping, colour matching, dominant-colour separations
pip install "twat-image[scale]"     # OpenCV (recanvas, gray denoise, scaling) and Wand
pip install "twat-image[optimize]"  # PNG optimizer that needs no external binary
pip install "twat-image[psd]"       # layered PSD files
pip install "twat-image[macos]"     # background removal through Apple Vision
pip install "twat-image[genai]"     # AI generation and editing through twat-genai
pip install "twat-image[all]"       # all of the above
```

## Development install

```bash
git clone https://github.com/twardoch/twat-image
cd twat-image
pip install -e ".[dev,test]"
```

Or using [Hatch](https://hatch.pypa.io/):

```bash
pip install hatch
hatch run test          # run tests
hatch run lint          # lint + format check
hatch run type-check    # mypy
```
