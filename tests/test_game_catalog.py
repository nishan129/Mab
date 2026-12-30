from app.services.lottery_service import GAME_DURATIONS
from app.models.game import Game
from app.services.game_service import GameService
from sqlalchemy import select


def test_internal_catalog_upserts_every_configured_duration(db_session):
    game_id = next(iter(GAME_DURATIONS))
    game = db_session.get(Game, game_id)
    game.name = "stale catalog name"
    game.status = "INACTIVE"
    db_session.commit()

    inserted = GameService.ensure_internal_game_catalog(db_session)
    catalog = db_session.execute(
        select(Game).where(Game.provider == "INTERNAL", Game.category == "LOTTERY")
    ).scalars().all()
    by_id = {game.id: game for game in catalog}

    assert inserted == 0
    assert set(GAME_DURATIONS).issubset(by_id)
    assert by_id[game_id].name != "stale catalog name"
    assert by_id[game_id].status == "ACTIVE"


def test_game_catalog_includes_backend_supported_rounds(client):
    response = client.post("/api/get/game/list", json={})

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == 200
    games = payload["data"]["games"]
    indexed = {game["gameId"]: game for game in games}

    # These IDs come from the live backend's round configuration, not a UI fallback list.
    assert set(GAME_DURATIONS).issubset(indexed)
    assert all(indexed[game_id]["category"] == "LOTTERY" for game_id in GAME_DURATIONS)
    assert all(indexed[game_id]["provider"] == "INTERNAL" for game_id in GAME_DURATIONS)


def test_game_catalog_filters_use_real_categories_and_hot_flag(client):
    lottery_response = client.post("/api/get/game/list", json={"category": "LOTTERY"})
    hot_response = client.post("/api/get/game/list", json={"category": "HOT"})

    assert lottery_response.json()["status"] == 200
    assert all(game["category"] == "LOTTERY" for game in lottery_response.json()["data"]["games"])
    assert hot_response.json()["status"] == 200
    assert all(game["isHot"] is True for game in hot_response.json()["data"]["games"])


def test_public_catalog_get_matches_legacy_filtered_catalog(client):
    filters = {"category": "LOTTERY", "provider": "INTERNAL", "search": "WinGo"}
    public = client.get("/api/get/game/list", params=filters)
    legacy = client.post("/api/get/game/list", json=filters)

    assert public.status_code == legacy.status_code == 200
    assert public.json()["data"]["games"]
    assert public.json()["data"] == legacy.json()["data"]
