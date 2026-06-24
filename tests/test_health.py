import pytest


class TestHealthEndpoints:
    """Tests for health check endpoints."""

    def test_health_check_returns_200(self, client):
        """Health check should return 200 OK."""
        response = client.get("/health")
        assert response.status_code == 200
        data = response.json()
        assert "status" in data
        assert "version" in data
        assert "components" in data

    def test_health_check_has_required_components(self, client):
        """Health check should report on all system components."""
        response = client.get("/health")
        data = response.json()
        components = data["components"]
        assert "postgresql" in components
        assert "qdrant" in components
        assert "redis" in components
        assert "llm" in components

    def test_health_check_status_values(self, client):
        """Health check status should be either 'healthy' or 'degraded'."""
        response = client.get("/health")
        data = response.json()
        assert data["status"] in ["healthy", "degraded"]
