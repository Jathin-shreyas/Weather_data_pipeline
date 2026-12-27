"""Unit tests for the plain Python functions inside weather_pipeline.ipynb.

The functions are read straight from the notebook, so we test the real code
and not a copy of it. No Databricks or internet connection is needed.
"""
import ast
import json
import time
from datetime import datetime
from pathlib import Path

import pytest
import requests

NOTEBOOK = Path(__file__).parent.parent / "weather_pipeline.ipynb"


def load_from_notebook(*names):
    """Return the chosen functions and constants from the notebook."""
    cells = json.loads(NOTEBOOK.read_text(encoding="utf-8"))["cells"]
    code = "\n".join("".join(c["source"]) for c in cells if c["cell_type"] == "code")
    wanted = []
    for node in ast.parse(code).body:
        if isinstance(node, ast.FunctionDef) and node.name in names:
            wanted.append(node)
        elif isinstance(node, ast.Assign) and node.targets[0].id in names:
            wanted.append(node)
    space = {"requests": requests, "time": time, "datetime": datetime}
    exec(compile(ast.Module(wanted, []), str(NOTEBOOK), "exec"), space)
    return space


class FakeResponse:
    def __init__(self, status_code, headers=None):
        self.status_code = status_code
        self.headers = headers or {}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}")

    def json(self):
        return {"ok": True}


@pytest.fixture
def api(monkeypatch):
    """Replace the real API with a list of planned replies, and never really wait."""
    replies, waits = [], []

    def fake_get(url, params, timeout):
        reply = replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    monkeypatch.setattr(requests, "get", fake_get)
    monkeypatch.setattr(time, "sleep", waits.append)
    get_with_retry = load_from_notebook("MAX_TRIES", "get_with_retry")["get_with_retry"]
    return replies, waits, lambda: get_with_retry("https://example.com", {})


# ---------- retries ----------

def test_success_does_not_wait(api):
    replies, waits, call = api
    replies.append(FakeResponse(200))
    assert call() == {"ok": True}
    assert waits == []


def test_retries_with_longer_waits_each_time(api):
    replies, waits, call = api
    replies += [FakeResponse(503), requests.ConnectionError(), FakeResponse(200)]
    assert call() == {"ok": True}
    assert waits == [2, 4]


def test_waits_as_long_as_the_api_asks(api):
    replies, waits, call = api
    replies += [FakeResponse(429, {"Retry-After": "7"}), FakeResponse(200)]
    call()
    assert waits == [7]


def test_gives_up_after_five_tries(api):
    replies, waits, call = api
    replies += [FakeResponse(500)] * 5
    with pytest.raises(RuntimeError, match="5 tries"):
        call()
    assert waits == [2, 4, 8, 16]


def test_does_not_retry_our_own_mistakes(api):
    replies, waits, call = api
    replies.append(FakeResponse(400))
    with pytest.raises(requests.HTTPError):
        call()
    assert waits == []


# ---------- incremental loading ----------

@pytest.mark.parametrize(
    "latest_loaded, expected_days",
    [
        ({}, 30),                       # new city: full first load
        ({"Pune": "2026-12-25"}, 1),    # loaded today: only a small overlap
        ({"Pune": "2026-12-20"}, 6),    # missed 5 days: 5 + 1 day of overlap
        ({"Pune": "2026-01-01"}, 92),   # very old: stop at our 92-day limit
    ],
)
def test_days_to_fetch(latest_loaded, expected_days):
    space = load_from_notebook("FIRST_LOAD_DAYS", "days_to_fetch")
    space["latest_loaded"] = latest_loaded
    space["now_ist"] = datetime(2026, 12, 25, 22, 0)
    assert space["days_to_fetch"]("Pune") == expected_days


# ---------- city list ----------

def test_cities_are_unique_and_inside_india():
    cities = load_from_notebook("CITIES")["CITIES"]
    names = [city[0] for city in cities]
    assert len(names) == len(set(names))
    for name, _state, lat, lon, _limit in cities:
        assert 6 <= lat <= 37 and 68 <= lon <= 98, f"Check the coordinates of {name}"
