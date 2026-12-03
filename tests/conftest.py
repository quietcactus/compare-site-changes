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


@pytest.fixture
def session(tmp_path_factory):
    from wpcompare.session import Session

    s = Session()
    s.compare(
        workdir=str(tmp_path_factory.mktemp("work")),
        staging_theme=str(FIX / "theme-staging"), live_theme=str(FIX / "theme-live"),
        staging_sql=str(FIX / "staging.sql"), live_sql=str(FIX / "live.sql"),
    )
    yield s
    s.close()
