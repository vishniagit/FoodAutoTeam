"""One ASGI process: existing API under /api and an independently built SPA."""
import os
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI
from starlette.exceptions import HTTPException
from starlette.responses import FileResponse, HTMLResponse
from starlette.staticfiles import StaticFiles
from .main import app as api

ROOT = Path(__file__).resolve().parents[2]
PLACEHOLDER = '<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>SlimTeam</title><main><h1>SlimTeam</h1><p>Платформа готовится к запуску.</p></main></html>'


class PlatformStatic(StaticFiles):
    async def get_response(self, path, scope):
        # Assets, API typos and traversal must never masquerade as HTML.
        if path == 'api' or path.startswith(('api/', '../')) or '\\' in path:
            raise HTTPException(404)
        try:
            response = await super().get_response(path, scope)
        except HTTPException as error:
            if error.status_code != 404 or path.startswith('assets/') or Path(path).suffix:
                raise
            index = Path(self.directory) / 'index.html'
            response = FileResponse(index) if index.is_file() else HTMLResponse(PLACEHOLDER)
        response.headers['Cache-Control'] = 'public, max-age=31536000, immutable' if path.startswith('assets/') else 'no-cache'
        return response


def create_app(dist=None):
    @asynccontextmanager
    async def lifespan(app):
        # Mounted FastAPI apps do not automatically run their lifespan.
        async with api.router.lifespan_context(api):
            app.state.engine = api.state.engine
            yield

    app = FastAPI(title='SlimTeam Platform', lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware('http')
    async def security_headers(request, call_next):
        response = await call_next(request)
        response.headers['Content-Security-Policy'] = "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob: https://*.wbbasket.ru https://*.wb.ru https://cdn1.ozone.ru https://cdn2.ozone.ru https://ir.ozone.ru https://avatars.mds.yandex.net; font-src 'self'; connect-src 'self'; worker-src 'self' blob:; object-src 'none'; base-uri 'self'; frame-ancestors 'none'; form-action 'self'"
        response.headers['X-Frame-Options'] = 'DENY'
        response.headers['Referrer-Policy'] = 'strict-origin-when-cross-origin'
        response.headers['X-Content-Type-Options'] = 'nosniff'
        return response

    app.mount('/api', api)
    directory = Path(dist or os.getenv('PLATFORM_DIST', str(ROOT / 'apps/platform/dist')))
    # check_dir=False permits starting P0 before P1 produces the first bundle.
    static = PlatformStatic(directory=directory, check_dir=False, html=True)
    static.config_checked = True
    app.mount('/', static)
    return app


app = create_app()
