from app.main import app


def test_routes_registered() -> None:
    paths = app.openapi()["paths"]
    assert "/healthz" in paths
    assert "/v1/releases" in paths
    assert "/v1/entities/{entity_type}/{entity_slug}" in paths
    assert "/v1/search" in paths
    assert "/v1/docs/search" in paths
    assert "/v1/crafting/mod-pool" in paths
    assert "/v1/crafting/simulate-step" in paths
