---
this_file: PLAN.md
---

# twat-image: open work

- Try `rmbg`, `mask` and `unibg` on a real Mac: the Vision calls are only tested with a stand-in mask.
- Try `scale --engine wand` and `--engine sips` with the real tools; tests stand in for both.
- `gray2alpha.py` is over 300 lines; split colour parsing from the alpha code.
