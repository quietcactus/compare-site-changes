from pathlib import Path

import pytest

from wpcompare.phpser import make_rewriter
from wpcompare.workspace import Dump

FIX = Path(__file__).parent / "fixtures"


@pytest.fixture
def dumps(tmp_path):
    staging = Dump.load(FIX / "staging.sql", str(tmp_path / "s.sqlite"))
    live = Dump.load(FIX / "live.sql", str(tmp_path / "l.sqlite"))
    yield staging, live
    staging.close()
    live.close()


@pytest.fixture
def rw():
    return make_rewriter("https://example.test", "https://staging.example.test")
