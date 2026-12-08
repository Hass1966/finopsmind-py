import pytest

from finopsmind.connectors.synthetic import seed
from finopsmind.store import Store


@pytest.fixture
def store(tmp_path):
    s = Store(f"sqlite:///{tmp_path / 'test.db'}")
    seed(s)
    return s
