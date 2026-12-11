"""Shareable, offline-by-default diagnostics. Never print credentials or raw env."""

from __future__ import annotations

import asyncio
import os
import platform
from importlib.metadata import PackageNotFoundError, version
from typing import Any

from . import config
from .errors import ExtSearchError
from .marketplaces import REGISTRY
from .proxies import get_pool

PACKAGES = {
    "curl_cffi": True, "beautifulsoup4": True,
    "mcp": False, "fastapi": False, "uvicorn": False, "playwright": False,
}


async def diagnose(*, network: bool = False) -> dict[str, Any]:
    """Inspect installation without filesystem writes or requests by default."""
    packages = {}
    for name, required in PACKAGES.items():
        try:
            installed = version(name)
        except PackageNotFoundError:
            installed = None
        packages[name] = {"version": installed, "required": required}

    report: dict[str, Any] = {
        "version": config.__version__,
        "python": platform.python_version(),
        "platform": platform.system(),
        "ok": all(p["version"] is not None for p in packages.values() if p["required"]),
        "packages": packages,
        "marketplaces": len(REGISTRY),
        "settings": {
            "timeout": config.TIMEOUT,
            "min_interval": config.MIN_INTERVAL,
            "cache_ttl": config.CACHE_TTL,
            "max_body": config.MAX_BODY,
        },
        "storage": {
            "response_cache": "process memory",
            "browser_profile_exists": config.PROFILE_DIR.is_dir(),
            "saved_database_exists": (config.HOME_DIR / "saved-searches.sqlite3").is_file(),
            "paths": "omitted for privacy; diagnostics do not create directories",
        },
        "proxies": {"count": len(get_pool()), "addresses": "omitted for privacy"},
        "warnings": [
            "Installed versions do not prove optional integrations work.",
            "Marketplace registry flags are historical, not current health checks.",
            "HTTP API has no built-in authentication; keep it private.",
        ],
        "network": {"enabled": network, "status": "not_requested"},
        "optional_access": {
            name: bool(os.environ.get(variable))
            for name, variable in {
                "github_token": "EXTSEARCH_GITHUB_TOKEN",
                "stackexchange_key": "EXTSEARCH_STACKEXCHANGE_KEY",
                "mouser_key": "EXTSEARCH_MOUSER_KEY",
                "digikey_client_id": "EXTSEARCH_DIGIKEY_CLIENT_ID",
                "digikey_access_token": "EXTSEARCH_DIGIKEY_ACCESS_TOKEN",
                "feed_configuration": "EXTSEARCH_FEEDS",
            }.items()
        },
    }
    if network:
        from .net import fetch_json
        target = "https://search.rozetka.com.ua/ua/search/api/v6/"
        try:
            payload = await asyncio.wait_for(fetch_json(
                target, {"front-type": "xl", "country": "UA", "lang": "ua",
                         "text": "esp32", "page": 1},
                retries=0, timeout=8, ttl=0, source="rozetka",
            ), timeout=10)
            data = payload.get("data") if isinstance(payload, dict) else None
            if not isinstance(data, dict) or not isinstance(data.get("goods"), list):
                raise ExtSearchError("bad_response", "unexpected search response")
            report["network"] = {
                "enabled": True, "target": target, "status": "ok",
                "search_ids": len(data["goods"]),
                "scope": "search endpoint only; cards/prices were not tested",
            }
        except (ExtSearchError, asyncio.TimeoutError) as exc:
            report["network"] = {
                "enabled": True, "target": target,
                "status": exc.code if isinstance(exc, ExtSearchError) else "timeout",
                "scope": "search endpoint only; no retries or protection bypass",
            }
            report["ok"] = False
    return report


def format_report(report: dict[str, Any]) -> str:
    lines = [
        f"extsearch {report['version']} — installation diagnostics",
        f"Python {report['python']} / {report['platform']}",
        f"Registry: {report['marketplaces']} adapters (not a live health result)",
    ]
    for name, package in report["packages"].items():
        state = package["version"] or "not installed"
        lines.append(f"  {name}: {state}" + (" [optional]" if not package["required"] else ""))
    lines.extend([
        f"Proxy count: {report['proxies']['count']} (addresses and credentials omitted)",
        "Response cache: process memory; filesystem paths omitted",
        f"Network check: {report['network']['status']}",
    ])
    lines.extend("Warning: " + warning for warning in report["warnings"])
    return "\n".join(lines)
