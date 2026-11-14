"""Application-relative ASGI path, including when the core is mounted at /api."""
from starlette.types import Scope


def app_path(scope: Scope) -> str:
    path: str = scope.get('path', '')
    root: str = scope.get('root_path', '').rstrip('/')
    if root and (path == root or path.startswith(root + '/')):
        return path[len(root):] or '/'
    return path
