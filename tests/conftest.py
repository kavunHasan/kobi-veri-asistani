import pytest

from kobi.config import DB_PATH


@pytest.fixture(scope="session", autouse=True)
def database():
    if not DB_PATH.exists():
        from kobi.datagen import build_database

        build_database()
    return DB_PATH


@pytest.fixture
def con():
    from kobi.db import connect

    c = connect()
    yield c
    c.close()
