"""G.7: when a build runs the build123d volume check."""
import pytest

from bimforge.author.families.registry import volume_check_wanted


@pytest.mark.parametrize("env,step,flag,want", [
    (None, False, None, False),   # default build: skipped
    (None, True, None, True),     # STEP build: runs
    ("1", False, None, True),     # CI / corpus
    ("off", True, None, False),
    ("", False, None, False),     # empty or blank: unset, the STEP rule
    ("  ", True, None, True),
    ("1", False, False, False),   # explicit flag wins
    (None, False, True, True),
])
def test_volume_check_wanted(monkeypatch, env, step, flag, want):
    monkeypatch.delenv("BIMFORGE_VOLUME_CHECK", raising=False)
    if env is not None:
        monkeypatch.setenv("BIMFORGE_VOLUME_CHECK", env)
    assert volume_check_wanted(flag, step) is want
