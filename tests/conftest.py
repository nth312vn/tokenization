"""Test configuration and fixtures."""

import asyncio
from typing import AsyncGenerator, Generator

import pytest
import pytest_asyncio
from httpx import AsyncClient

from tokenization.app import app
from tokenization.core.config import get_settings


@pytest.fixture(scope="session")
def event_loop() -> Generator[asyncio.AbstractEventLoop, None, None]:
    """Create event loop for async tests."""
    loop = asyncio.new_event_loop()
    yield loop
    loop.close()


@pytest_asyncio.fixture(scope="session")
async def initialize_databases():
    """Initialize test databases."""
    settings = get_settings()
    # Override with test database settings
    # TODO: Set up test databases

    yield

    # Cleanup


@pytest_asyncio.fixture
async def client() -> AsyncGenerator[AsyncClient, None]:
    """Create async test client."""
    async with AsyncClient(app=app, base_url="http://test") as ac:
        yield ac


@pytest.fixture
def auth_headers() -> dict[str, str]:
    """Create authentication headers."""
    # TODO: Generate valid JWT token
    return {"Authorization": "Bearer test-token"}


@pytest.fixture
def admin_headers() -> dict[str, str]:
    """Create admin authentication headers."""
    return {"Authorization": "Bearer admin-test-token"}
