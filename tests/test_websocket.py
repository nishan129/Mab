from app.websocket.endpoint import router


def test_raw_jwt_path_websocket_route_is_removed():
    assert {route.path for route in router.routes} == {"/ws"}
