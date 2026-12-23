---
this_file: TODO.md
---

# TODO

- [ ] Try `rmbg`, `mask` and `unibg` on macOS with real photographs
- [ ] Separate colour parsing from alpha processing in `gray2alpha.py`

For offline tests, set `UV_OFFLINE=1`, point `UV_FIND_LINKS` at a local wheel directory containing twat 3.0.0 and run
`PYTHONPATH="$PWD/../../../src:$PWD/src" uvx hatch test`. If the sandbox blocks localhost sockets, set
`PYTEST_ADDOPTS="-p no:rerunfailures"`. In an existing test environment use
`PYTHONPATH="$PWD/../../../src:$PWD/src" python -m pytest -c pyproject.toml`.
