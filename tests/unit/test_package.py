from importlib.metadata import version

import travelmind


def test_installed_version_matches_package() -> None:
    assert version("travelmind") == travelmind.__version__
