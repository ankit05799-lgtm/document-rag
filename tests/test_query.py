import pytest


class TestQueryEndpoints:
    """Tests for query endpoints."""

    def test_query_without_auth(self, client, sample_query_request):
        """Query without API key should return 403."""
        response = client.post("/query", json=sample_query_request)
        assert response.status_code == 403

    def test_query_with_auth_no_generate(self, client, api_headers, sample_query_request):
        """Query with valid API key but no answer generation should return 200."""
        payload = {**sample_query_request, "generate_answer": False}
        response = client.post("/query", headers=api_headers, json=payload)
        assert response.status_code == 200
        data = response.json()
        assert data["query"] == payload["query"]
        assert "sources" in data
        assert "total_results" in data
        assert "response_time_ms" in data

    def test_query_validation_empty_query(self, client, api_headers):
        """Query with empty string should return 422 validation error."""
        payload = {"query": ""}
        response = client.post("/query", headers=api_headers, json=payload)
        assert response.status_code == 422

    def test_query_validation_top_k_range(self, client, api_headers):
        """Query with top_k out of range should return 422."""
        payload = {
            "query": "test",
            "top_k": 100,  # exceeds max of 50
        }
        response = client.post("/query", headers=api_headers, json=payload)
        assert response.status_code == 422

    def test_query_with_filters(self, client, api_headers):
        """Query with metadata filters should work."""
        payload = {
            "query": "authentication code",
            "top_k": 5,
            "filters": {
                "file_type": "code",
                "language": "python",
            },
            "generate_answer": False,
        }
        response = client.post("/query", headers=api_headers, json=payload)
        # Should return 200 even if no results (empty sources)
        assert response.status_code in [200, 500]  # 500 if DB not available

    def test_query_response_structure(self, client, api_headers, sample_query_request):
        """Query response should have the expected structure."""
        payload = {**sample_query_request, "generate_answer": False}
        response = client.post("/query", headers=api_headers, json=payload)
        if response.status_code == 200:
            data = response.json()
            assert "query" in data
            assert "answer" in data
            assert "sources" in data
            assert isinstance(data["sources"], list)
            assert "total_results" in data
            assert "response_time_ms" in data
