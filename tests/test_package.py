# this_file: tests/test_package.py

import twat_image


def test_version():
    """Verify package exposes version."""
    assert twat_image.__version__
