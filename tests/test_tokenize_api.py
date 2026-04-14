"""Tests for tokenize API."""

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_tokenize_success(client: AsyncClient, auth_headers: dict[str, str]):
    """Test successful tokenization."""
    response = await client.post(
        "/v1/tokenize",
        headers=auth_headers,
        json={
            "system": "payment_system",
            "domain": "card",
            "version": "v1",
            "data": [
                {
                    "field": "card_number",
                    "value": "4111111111111111",
                }
            ],
        },
    )

    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert "data" in data
    assert "results" in data["data"]
    assert len(data["data"]["results"]) == 1


@pytest.mark.asyncio
async def test_tokenize_permission_denied(client: AsyncClient):
    """Test tokenization with insufficient permissions."""
    response = await client.post(
        "/v1/tokenize",
        headers={"Authorization": "Bearer unauthorized-token"},
        json={
            "system": "payment_system",
            "domain": "card",
            "version": "v1",
            "data": [
                {
                    "field": "card_number",
                    "value": "4111111111111111",
                }
            ],
        },
    )

    assert response.status_code == 403


@pytest.mark.asyncio
async def test_tokenize_invalid_system(client: AsyncClient, auth_headers: dict[str, str]):
    """Test tokenization with non-existent system."""
    response = await client.post(
        "/v1/tokenize",
        headers=auth_headers,
        json={
            "system": "nonexistent_system",
            "domain": "card",
            "version": "v1",
            "data": [
                {
                    "field": "card_number",
                    "value": "4111111111111111",
                }
            ],
        },
    )

    assert response.status_code == 500
    data = response.json()
    assert data["success"] is False
