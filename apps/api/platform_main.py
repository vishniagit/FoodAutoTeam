"""One ASGI process: existing API under /api and an independently built SPA."""
import asyncio
import os
import re
import posixpath
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from fastapi import BackgroundTasks, FastAPI, Depends, Request, Response
from starlette.exceptions import HTTPException
from starlette.responses import FileResponse, HTMLResponse, RedirectResponse
from starlette.staticfiles import StaticFiles
from starlette.middleware.gzip import GZipMiddleware
from sqlalchemy.exc import SQLAlchemyError
from .main import app as api
from .domains import public_site
from .services.site_api import SiteError
from .services.site_credentials import PublicSiteState
from .security import db_session
from .services import marketing_links, published_media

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
        hashed_photo = re.fullmatch(r'vendor/photocraft/photocraft-web-[0-9a-f]+(?:_bg)?\.(?:js|wasm)', path)
        response.headers['Cache-Control'] = 'public, max-age=31536000, immutable' if path.startswith('assets/') or hashed_photo else 'no-cache'
        return response


def create_app(dist=None):
    @asynccontextmanager
    async def lifespan(app):
        # Mounted FastAPI apps do not automatically run their lifespan.
        async with api.router.lifespan_context(api):
            app.state.engine = api.state.engine
            async def flush_usage():
                while True:
                    await asyncio.sleep(5)
                    await asyncio.to_thread(app.state.public_site.usage.flush, app.state.engine)

            task = asyncio.create_task(flush_usage())
            try:
                yield
            finally:
                task.cancel()
                with suppress(asyncio.CancelledError):
                    await task
                await asyncio.to_thread(app.state.public_site.usage.flush, app.state.engine, final=True)

    app = FastAPI(title='SlimTeam Platform', lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.public_site = PublicSiteState()
    app.include_router(public_site.router)
    app.add_exception_handler(SiteError, public_site.handle_error)
    app.middleware('http')(public_site.boundary)
    app.state.media_limiter = published_media.PublicMediaLimiter()
    app.state.short_limiter = published_media.PublicMediaLimiter(limit=120)
    app.add_middleware(GZipMiddleware, minimum_size=1000, compresslevel=4)

    @app.get('/media/{filename:path}')
    def media(filename: str, request: Request, db=Depends(db_session)):
        # uvicorn trusts forwarded peers only from the configured Caddy address.
        peer = request.client.host if request.client else 'unknown'
        if not request.app.state.media_limiter.allow(peer):
            return Response(status_code=429, headers={'Retry-After': '60', 'Cache-Control': 'no-store'})
        try:
            row = published_media.public_read(db, filename)
        except SQLAlchemyError:
            # Never let SQL exception parameters expose the public URL token.
            return Response(status_code=503, headers={'Cache-Control': 'no-store'})
        if row is None:
            return Response(status_code=404, headers={'Cache-Control': 'no-store'})
        return Response(row.data, media_type=row.content_type, headers={
            'Cache-Control': 'public, max-age=86400',
            'ETag': '"' + row.sha256 + '"', 'Content-Disposition': 'inline',
            'X-Content-Type-Options': 'nosniff'})

    @app.get('/go/{code}')
    @app.head('/go/{code}')
    def short_link(code: str, request: Request, background: BackgroundTasks, db=Depends(db_session)):
        peer = request.client.host if request.client else 'unknown'
        headers = {'Cache-Control': 'no-store', 'Referrer-Policy': 'no-referrer-when-downgrade'}
        if not request.app.state.short_limiter.allow(peer):
            return Response(status_code=429, headers={**headers, 'Retry-After': '60'})
        try:
            target = marketing_links.public_target(db, code)
        except SQLAlchemyError:
            return Response(status_code=503, headers=headers)
        if target is None:
            return HTMLResponse('<!doctype html><html lang="ru"><meta charset="utf-8">'
                                '<meta name="viewport" content="width=device-width">'
                                '<title>Ссылка не найдена</title><main><h1>Ссылка не найдена</h1></main></html>',
                                status_code=404, headers=headers)
        event = marketing_links.click_event(peer, request.headers.get('user-agent', ''),
                                            request.headers.get('referer', ''), request.method)
        background.add_task(marketing_links.background_click, request.app.state.engine, target.id, target.tenant_id, event)
        return RedirectResponse(target.target_url, status_code=302, headers=headers)

    @app.middleware('http')
    async def security_headers(request, call_next):
        response = await call_next(request)
        response.headers.setdefault('Content-Security-Policy', "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob: https://*.wbbasket.ru https://*.wb.ru https://cdn1.ozone.ru https://cdn2.ozone.ru https://ir.ozone.ru https://avatars.mds.yandex.net; font-src 'self'; connect-src 'self'; worker-src 'self' blob:; object-src 'none'; base-uri 'self'; frame-ancestors 'none'; form-action 'self'")
        photo = posixpath.normpath(request.url.path).startswith('/vendor/photocraft/')
        if photo:
            response.headers['Content-Security-Policy'] = "default-src 'self'; script-src 'self' 'unsafe-inline' 'wasm-unsafe-eval'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self' data:; connect-src 'self' blob:; worker-src 'self' blob:; object-src 'none'; base-uri 'self'; frame-ancestors 'self'; form-action 'self'"
        response.headers['X-Frame-Options'] = 'SAMEORIGIN' if photo else 'DENY'
        response.headers.setdefault('Referrer-Policy', 'strict-origin-when-cross-origin')
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers.setdefault('Strict-Transport-Security', 'max-age=31536000; includeSubDomains')
        response.headers.setdefault('Permissions-Policy', 'camera=(), microphone=(), geolocation=(), payment=()')
        response.headers.setdefault('Cross-Origin-Opener-Policy', 'same-origin')
        return response

    app.mount('/api', api)
    directory = Path(dist or os.getenv('PLATFORM_DIST', str(ROOT / 'apps/platform/dist')))
    # check_dir=False permits starting P0 before P1 produces the first bundle.
    static = PlatformStatic(directory=directory, check_dir=False, html=True)
    static.config_checked = True
    app.mount('/', static)
    return app


app = create_app()
