"""Shared test fixtures for the rentalfinder test suite."""

import os
import shutil
import tempfile

import pytest

from src.database import ListingDatabase


@pytest.fixture
def temp_db():
    """Create a temporary SQLite database for testing."""
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    db = ListingDatabase(path)
    yield db
    db.close()
    if os.path.exists(path):
        os.unlink(path)


@pytest.fixture
def temp_cache_dir():
    """Create a temporary directory for cache testing."""
    d = tempfile.mkdtemp()
    yield d
    shutil.rmtree(d, ignore_errors=True)


@pytest.fixture
def db_session():
    """Create an in-memory SQLAlchemy session for testing."""
    from sqlalchemy import create_engine

    from src.models.db_models import get_session, init_db

    engine = create_engine("sqlite:///:memory:")
    init_db(engine)
    session = get_session(engine)
    yield session
    session.close()
