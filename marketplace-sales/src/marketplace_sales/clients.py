"""Authenticated read clients. No secret values appear in error messages."""
import json
import os
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


def _request(url, headers, payload=None):
    data = None if payload is None else json.dumps(payload).encode()
    request = Request(url, data=data, headers={**headers, "Content-Type": "application/json"})
    try:
        with urlopen(request, timeout=30) as response:
            return json.load(response)
    except HTTPError as exc:
        raise RuntimeError(f"Marketplace API returned HTTP {exc.code}") from None
    except URLError:
        raise RuntimeError("Marketplace API connection failed") from None


class WildberriesClient:
    def __init__(self, token=None):
        self._token = token if token is not None else os.getenv("WB_API_TOKEN", "")
        if not self._token.strip():
            raise ValueError("Set WB_API_TOKEN")

    def sales_page(self, date_from):
        """One raw page of sales/returns; caller manages lastChangeDate pagination."""
        url = "https://statistics-api.wildberries.ru/api/v1/supplier/sales?" + urlencode({"dateFrom": date_from, "flag": 0})
        return _request(url, {"Authorization": self._token})


class OzonClient:
    def __init__(self, client_id=None, api_key=None):
        self._client_id = client_id if client_id is not None else os.getenv("OZON_CLIENT_ID", "")
        self._api_key = api_key if api_key is not None else os.getenv("OZON_API_KEY", "")
        if not self._client_id.strip() or not self._api_key.strip():
            raise ValueError("Set OZON_CLIENT_ID and OZON_API_KEY")

    def read(self, endpoint, payload):
        """Read an explicitly selected Seller API listing/report endpoint."""
        # Fixed host, allowlisted read-only operations; no arbitrary URL or writes.
        allowed = {"/v3/posting/fbo/list", "/v4/posting/fbs/list", "/v1/finance/accrual/by-day", "/v1/finance/accrual/types", "/v1/finance/accrual/postings"}
        if endpoint not in allowed:
            raise ValueError("Unsupported read endpoint")
        return _request("https://api-seller.ozon.ru" + endpoint,
                        {"Client-Id": self._client_id, "Api-Key": self._api_key}, payload)
