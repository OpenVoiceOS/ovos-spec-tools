import pytest

from ovos_spec_tools import expansion


@pytest.fixture(autouse=True)
def _empty_sample_set_cache():
    """expand() keeps sample sets for the whole process; a test starts without them."""
    expansion._SAMPLE_SETS.clear()
    yield
    expansion._SAMPLE_SETS.clear()
