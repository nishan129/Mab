"""Exercise the built Road Crossing UI against the actual local SAT test services."""
from __future__ import annotations

import os
import logging
import subprocess
import sys
import threading
import time
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

from sqlalchemy.engine import make_url

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main() -> None:
    from app.config import settings

    database = make_url(settings.DATABASE_URL.get_secret_value())
    if (database.get_backend_name() != 'postgresql' or database.host not in {'localhost', '127.0.0.1', '::1'}
            or 'test' not in (database.database or '').lower()):
        raise RuntimeError('Browser smoke test requires a local PostgreSQL test database.')
    redis_url = settings.REDIS_URL.get_secret_value() if settings.REDIS_URL else ''
    redis_target = urlsplit(redis_url)
    if redis_target.hostname not in {'localhost', '127.0.0.1', '::1'} or redis_target.path != '/15':
        raise RuntimeError('Browser smoke test requires local Redis DB 15.')

    from redis import Redis
    redis = Redis.from_url(redis_url, socket_connect_timeout=2, socket_timeout=2)
    redis.ping()
    origin = 'http://127.0.0.1:8765'
    settings.TESTING = True
    settings.ENVIRONMENT = 'testing'
    settings.AUTH_COOKIE_SECURE = False
    free_play = '--free' in sys.argv
    approval_ui = '--admin-approval' in sys.argv
    if free_play and approval_ui:
        raise RuntimeError('Admin approval UI verification requires paid-mode test configuration.')
    # Enter through Free Play in both tests, then exercise the mode switch.
    settings.ROAD_CROSSING_FREE_PLAY_ENABLED = True
    settings.ROAD_CROSSING_WAGERING_ENABLED = not free_play
    settings.OUTBOX_ROAD_CROSSING_ENABLED = True
    settings.SENTRY_DSN = None
    settings.BACKEND_CORS_ORIGINS = [origin]
    settings.WS_ALLOWED_ORIGINS = [origin]
    settings.API_WEBSOCKET_ROUTES_ENABLED = True
    settings.AVIATOR_ENGINE_MODE = 'off'

    from app.database import Base, SessionLocal, engine
    from app.main import app
    from app.models.game import Game
    from app.models.user import User
    from app.models.wallet import Wallet
    from app.services.game_service import GameService
    from app.services.road_crossing_service import ensure_default_ruleset, submit_ruleset, approve_ruleset, pause_wagering
    from app.core.security import create_access_token
    from app.workers.outbox_relay import publish_one
    from fastapi.staticfiles import StaticFiles
    from fastapi.responses import FileResponse
    import uvicorn
    logging.getLogger('app.database').setLevel(logging.WARNING)
    logging.getLogger('sat_gaming').setLevel(logging.WARNING)

    env = os.environ.copy()
    env.update(VITE_API_URL=origin, VITE_WS_URL=origin)
    npm = 'npm.cmd' if os.name == 'nt' else 'npm'
    subprocess.run([npm, 'run', 'build'], cwd=ROOT / 'frontend', env=env, check=True)
    dist = ROOT / 'frontend' / 'dist'
    app.mount('/assets', StaticFiles(directory=dist / 'assets'), name='browser-smoke-assets')
    app.mount('/images', StaticFiles(directory=dist / 'images'), name='browser-smoke-images')

    @app.get('/road-crossing', include_in_schema=False)
    @app.get('/games', include_in_schema=False)
    @app.get('/admin', include_in_schema=False)
    def road_page():
        return FileResponse(dist / 'index.html')

    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        GameService.ensure_internal_game_catalog(db)
        ruleset = ensure_default_ruleset(db)
        admins = [User(mobile=f'rca{uuid4().hex[:12]}', role='ADMIN', status='ACTIVE') for _ in range(2)]
        player = User(mobile=f'rcp{uuid4().hex[:12]}', nickname='Road browser test', role='PLAYER',
            status='ACTIVE', age_verified=True, state='Maharashtra')
        db.add_all([*admins, player]); db.flush()
        db.add(Wallet(user_id=player.id, cash_balance=Decimal('1000.00'), bonus_balance=Decimal('110.00')))
        db.commit()
        game = db.get(Game, 'road_crossing')
        if approval_ui:
            if ruleset.status == 'ACTIVE':
                pause_wagering(db, admin_id=admins[0].id, reason='Local approval interface regression test')
            if ruleset.status == 'PENDING_APPROVAL':
                raise RuntimeError('Run the approval interface test with a draft or paused local test ruleset.')
            env['ROAD_TEST_ADMIN_TOKENS'] = ','.join(create_access_token(admin.id, role="ADMIN") for admin in admins)
        elif not free_play and (ruleset.status != 'ACTIVE' or game.status != 'ACTIVE'):
            if ruleset.status != 'PENDING_APPROVAL':
                submit_ruleset(db, ruleset_id=ruleset.id, admin_id=admins[0].id, reason='Local browser smoke test')
            approve_ruleset(db, ruleset_id=ruleset.id, admin_id=admins[1].id, reason='Local browser smoke test')
        env['ROAD_TEST_ACCESS_TOKEN'] = create_access_token(player.id)
        env['ROAD_TEST_COOKIE_NAME'] = settings.AUTH_COOKIE_NAME
        env['ROAD_TEST_ORIGIN'] = origin
        env['ROAD_TEST_MODE'] = 'free' if free_play else 'paid'

    server = uvicorn.Server(uvicorn.Config(app, host='127.0.0.1', port=8765, log_level='warning', access_log=False))
    server_thread = threading.Thread(target=server.run, daemon=True)
    stop = threading.Event()

    def relay() -> None:
        while not stop.is_set():
            if publish_one(SessionLocal, redis) == 'idle':
                stop.wait(.1)

    relay_thread = threading.Thread(target=relay, daemon=True)
    try:
        server_thread.start()
        deadline = time.monotonic() + 15
        while not server.started and server_thread.is_alive() and time.monotonic() < deadline:
            time.sleep(.1)
        if not server.started:
            raise RuntimeError('Local SAT test server did not start.')
        relay_thread.start()
        subprocess.run(['node', 'road-crossing-browser-smoke.mjs'], cwd=ROOT / 'frontend', env=env, check=True, timeout=240)
    finally:
        stop.set()
        server.should_exit = True
        if relay_thread.is_alive(): relay_thread.join(5)
        if server_thread.is_alive(): server_thread.join(10)
        redis.close()


if __name__ == '__main__':
    main()
