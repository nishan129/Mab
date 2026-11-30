def test_game_launch_url_reports_not_available(client):
    response = client.post("/api/og/game/url", json={"gameId": "jili_cai_shen"})

    assert response.status_code == 501
    assert response.json()["message"] == "Game provider launch is not available yet"
