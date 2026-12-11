"""Explicit, local-only saved searches and bounded observation history."""

from __future__ import annotations

import json
import os
import re
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .config import HOME_DIR
from .discovery import KINDS, discovery_search
from .errors import ExtSearchError


class SavedSearches:
    """Constructing/listing does not create files. Saving/running is opt-in."""

    def __init__(self, path: str | Path | None = None):
        self.path = Path(path) if path is not None else HOME_DIR / "saved-searches.sqlite3"

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        try:
            fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            pass
        else:
            os.close(fd)
        db = sqlite3.connect(self.path, timeout=5)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        try:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS searches (
                name TEXT PRIMARY KEY, kind TEXT NOT NULL, query TEXT NOT NULL,
                options TEXT NOT NULL, created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS observations (
                id INTEGER PRIMARY KEY, name TEXT NOT NULL REFERENCES searches(name) ON DELETE CASCADE,
                observed_at TEXT NOT NULL, payload TEXT NOT NULL
            );
            """)
            with db:
                yield db
        finally:
            db.close()

    @staticmethod
    def _name(name: str) -> None:
        if not isinstance(name, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", name):
            raise ExtSearchError("bad_argument", "name must contain 1..64 letters, digits, _ or -")

    def list(self) -> dict[str, Any]:
        if not self.path.exists():
            return {"searches": []}
        with self._connect() as db:
            rows = [dict(row) for row in db.execute(
                "SELECT name,kind,query,created_at FROM searches ORDER BY name")]
        return {"searches": rows}

    def save(self, name: str, kind: str, query: str,
             options: dict[str, Any] | None = None) -> dict[str, Any]:
        self._name(name)
        if kind not in (*KINDS, "marketplaces"):
            raise ExtSearchError("bad_argument", "unsupported saved-search kind")
        if not isinstance(query, str) or not query.strip() or len(query) > 1000:
            raise ExtSearchError("bad_argument", "query must contain 1..1000 characters")
        options = {} if options is None else options
        allowed = {"limit", "page", "where", "sort", "price_min", "price_max",
                   "min_rating", "hydrate", "deadline", "concurrency", "filters"}
        if not isinstance(options, dict) or set(options) - allowed:
            raise ExtSearchError("bad_argument", "unsupported saved-search options; secrets must not be stored")
        if kind != "marketplaces" and set(options) - {"limit", "page", "filters"}:
            raise ExtSearchError("bad_argument", "discovery searches accept only limit, page and filters")
        if kind == "marketplaces" and "filters" in options:
            raise ExtSearchError("bad_argument", "marketplace searches do not accept filters")
        # Filters are provider parameters, never arbitrary authentication or URLs.
        if "filters" in options:
            function = KINDS[kind]
            import inspect
            filters = options["filters"]
            if not isinstance(filters, dict) or set(filters) - set(inspect.signature(function).parameters):
                raise ExtSearchError("bad_argument", "unsupported filters")
        payload = json.dumps(options, allow_nan=False)
        if len(payload) > 8192:
            raise ExtSearchError("bad_argument", "saved options exceed size limit")
        with self._connect() as db:
            if db.execute("SELECT 1 FROM searches WHERE name=?", (name,)).fetchone():
                raise ExtSearchError("bad_argument", "name already exists; delete it explicitly before replacing")
            db.execute("INSERT INTO searches VALUES (?,?,?,?,?)",
                       (name, kind, query.strip(), payload, datetime.now(timezone.utc).isoformat()))
        return {"name": name, "saved": True}

    def delete(self, name: str) -> dict[str, Any]:
        self._name(name)
        if not self.path.exists():
            raise ExtSearchError("not_found", "saved search not found")
        with self._connect() as db:
            cursor = db.execute("DELETE FROM searches WHERE name=?", (name,))
            if not cursor.rowcount:
                raise ExtSearchError("not_found", "saved search not found")
        return {"name": name, "deleted": True}

    def history(self, name: str) -> dict[str, Any]:
        self._name(name)
        if not self.path.exists():
            return {"name": name, "observations": []}
        with self._connect() as db:
            rows = [dict(r) for r in db.execute(
                "SELECT id,observed_at FROM observations WHERE name=? ORDER BY id DESC LIMIT 20", (name,))]
        return {"name": name, "observations": rows}

    async def run(self, name: str) -> dict[str, Any]:
        self._name(name)
        if not self.path.exists():
            raise ExtSearchError("not_found", "saved search not found")
        with self._connect() as db:
            row = db.execute("SELECT * FROM searches WHERE name=?", (name,)).fetchone()
            previous = db.execute("SELECT payload FROM observations WHERE name=? ORDER BY id DESC LIMIT 1",
                                  (name,)).fetchone()
        if row is None:
            raise ExtSearchError("not_found", "saved search not found")
        options = json.loads(row["options"])
        if row["kind"] == "marketplaces":
            from .search import search
            result = await search(row["query"], **options)
        else:
            result = await discovery_search(row["kind"], row["query"], **options)
        old = {r["id"]: r for r in json.loads(previous["payload"]).get("items", [])} if previous else {}
        changes = []
        for item in result.get("items", []):
            before = old.get(item["id"])
            if before is None:
                changes.append({"id": item["id"], "change": "new_in_observed_results"})
            elif (item.get("price") is not None and before.get("price") is not None
                  and item.get("currency") and item.get("currency") == before.get("currency")
                  and item["price"] != before["price"]):
                changes.append({"id": item["id"], "change": "observed_price_change",
                                "before": before["price"], "after": item["price"],
                                "currency": item.get("currency")})
        # Missing rows are NOT evidence that an offer disappeared or was sold.
        snapshot = json.dumps(result, ensure_ascii=False, allow_nan=False)
        with self._connect() as db:
            db.execute("INSERT INTO observations(name,observed_at,payload) VALUES (?,?,?)",
                       (name, datetime.now(timezone.utc).isoformat(), snapshot))
            db.execute("DELETE FROM observations WHERE name=? AND id NOT IN "
                       "(SELECT id FROM observations WHERE name=? ORDER BY id DESC LIMIT 20)", (name, name))
        return {"name": name, "result": result, "changes": changes,
                "notes": ["Observation history only; missing results do not establish removal or stock changes."]}


async def saved_search(action: str, name: str | None = None, kind: str | None = None,
                        query: str | None = None, options: dict[str, Any] | None = None) -> dict[str, Any]:
    store = SavedSearches()
    try:
        if action == "list":
            return store.list()
        if action == "save":
            return store.save(name, kind, query, options)
        if action == "delete":
            return store.delete(name)
        if action == "history":
            return store.history(name)
        if action == "run":
            return await store.run(name)
    except (sqlite3.Error, OSError):
        raise ExtSearchError("unavailable", "local saved-search database is unavailable") from None
    except (TypeError, ValueError):
        raise ExtSearchError("bad_argument", "invalid saved-search arguments") from None
    raise ExtSearchError("bad_argument", "action must be list, save, delete, history or run")
