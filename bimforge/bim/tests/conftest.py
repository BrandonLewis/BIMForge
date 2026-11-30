"""Fixtures the bim tests share: `built`, every example and conformance
spec built once a run, for test_conformance.py and test_readiness.py."""
import pytest


@pytest.fixture(scope="session")
def built(tmp_path_factory) -> dict:
    """Every example and conformance spec, built once a run
    (_conformance.build_all): test_conformance.py and test_readiness.py
    both read it. The build validates as it goes, which needs ifctester:
    without it the tests that read the build skip, and the others run."""
    pytest.importorskip("ifctester.ids")
    from bimforge.bim.tests._conformance import build_all
    return build_all(tmp_path_factory)
