import asyncio
import json

import pytest

from extsearch.cli import run
from extsearch.doctor import diagnose


def test_doctor_is_offline_and_does_not_leak_proxy_details(monkeypatch):
    from extsearch import net
    from extsearch.proxies import ProxyPool

    async def forbidden(*args, **kwargs):
        pytest.fail("offline doctor must not access the network")

    monkeypatch.setattr(net, "fetch_json", forbidden)
    monkeypatch.setattr("extsearch.doctor.get_pool",
                        lambda: ProxyPool(["http://alice:secret@private.example:8080"]))
    report = asyncio.run(diagnose())
    raw = json.dumps(report)
    assert report["network"]["status"] == "not_requested"
    assert report["proxies"]["count"] == 1
    for secret in ("alice", "secret", "private.example", "8080"):
        assert secret not in raw


def test_doctor_cli_json(capsys):
    assert run(["doctor", "--json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["marketplaces"] == 39
    assert report["ok"] is True


def test_doctor_cli_text(capsys):
    assert run(["doctor"]) == 0
    assert "not_requested" in capsys.readouterr().out


def test_doctor_opt_in_network_is_bounded(monkeypatch):
    calls = []

    async def fake_fetch(url, params, **kwargs):
        calls.append(kwargs)
        return {"data": {"goods": [{"id": 1}]}}

    monkeypatch.setattr("extsearch.net.fetch_json", fake_fetch)
    report = asyncio.run(diagnose(network=True))
    assert report["network"]["status"] == "ok"
    assert len(calls) == 1
    assert calls[0]["retries"] == 0
    assert calls[0]["ttl"] == 0


def test_doctor_network_error_is_redacted(monkeypatch):
    from extsearch import ExtSearchError

    async def fake_fetch(*args, **kwargs):
        raise ExtSearchError("blocked", "secret proxy password")

    monkeypatch.setattr("extsearch.net.fetch_json", fake_fetch)
    report = asyncio.run(diagnose(network=True))
    assert report["ok"] is False
    assert report["network"]["status"] == "blocked"
    assert "secret" not in json.dumps(report)


def test_status_table_matches_registered_sources():
    from pathlib import Path

    from extsearch import REGISTRY

    text = (Path(__file__).resolve().parent.parent / "docs/source-status.md").read_text()
    rows = [line.split("|")[1].strip() for line in text.splitlines() if line.startswith("| ")]
    assert set(rows[1:]) == set(REGISTRY)


def test_missing_core_dependency_is_reported(monkeypatch):
    from importlib.metadata import PackageNotFoundError

    def missing(name):
        raise PackageNotFoundError(name)

    monkeypatch.setattr("extsearch.doctor.version", missing)
    report = asyncio.run(diagnose())
    assert report["ok"] is False
    assert report["packages"]["curl_cffi"]["version"] is None
