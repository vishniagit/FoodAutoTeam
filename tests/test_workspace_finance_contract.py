"""The module split must preserve the established public finance contract."""

from collections import Counter
import json
from pathlib import Path

from fastapi.routing import iter_route_contexts
from apps.api.main import app


def test_financial_paths_keep_their_openapi_contract():
    expected = json.loads(
        (Path(__file__).parent / "contracts" / "workspace-finance.json").read_text()
    )
    schema = app.openapi()
    for path, methods in expected["paths"].items():
        for method, operation in methods.items():
            assert schema["paths"][path][method] == operation, (method, path)
    for name, definition in expected["schemas"].items():
        assert schema["components"]["schemas"][name] == definition, name


def test_financial_routes_are_registered_once():
    expected = json.loads(
        (Path(__file__).parent / "contracts" / "workspace-finance.json").read_text()
    )
    counts = Counter()
    for context in iter_route_contexts(app.routes):
        route = context.route
        for method in getattr(route, "methods", set()):
            counts[(method.lower(), context.path)] += 1
    for path, methods in expected["paths"].items():
        for method in methods:
            assert counts[(method, path)] == 1, (method, path)
