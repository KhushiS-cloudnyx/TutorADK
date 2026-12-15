import pytest
from sqlalchemy.orm import sessionmaker

from database.database import (
    Base,
    initialize_database,
    make_engine,
)


@pytest.fixture(autouse=True)
def isolate_default_database(tmp_path, monkeypatch):
    import services.persistence_service as persistence_module

    engine = make_engine(f"sqlite:///{(tmp_path / 'application-test.db').as_posix()}")
    initialize_database(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    monkeypatch.setattr(persistence_module, "SessionLocal", factory)
    yield
    engine.dispose()


@pytest.fixture
def db_engine(tmp_path):
    database_url = f"sqlite:///{(tmp_path / 'learning-test.db').as_posix()}"
    engine = make_engine(database_url)
    Base.metadata.create_all(engine)
    yield engine
    engine.dispose()


@pytest.fixture
def db_factory(db_engine):
    return sessionmaker(bind=db_engine, expire_on_commit=False)


@pytest.fixture
def persistence_service(db_factory):
    from services.persistence_service import PersistenceService

    return PersistenceService(db_factory)
