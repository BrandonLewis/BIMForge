import pytest


@pytest.fixture(scope="session")
def built(tmp_path_factory) -> dict:
    """Every example and conformance spec, built once a run
    (_conformance.build_all): test_conformance.py and test_readiness.py
    both read it."""
    from bimforge.bim.tests._conformance import build_all
    return build_all(tmp_path_factory)
