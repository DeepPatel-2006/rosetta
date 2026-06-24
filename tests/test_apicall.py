"""api_call step - JSON mapping, env-var (secret) handling, and driverless
execution, all offline by stubbing the HTTP fetch."""
import rosetta.executor.steps as steps
from rosetta.executor.runtime import Executor
from rosetta.models import SiteProfile
from rosetta.registry import load_registry


def _profile():
    return SiteProfile.from_raw({
        "site": "fakeapi",
        "base_url": "https://api.example",
        "actions": {
            "search": {"workflow": [
                {"api_call": {
                    "url": "{{base_url}}/search",
                    "headers": {"Authorization": "Bearer {{env.FAKE_KEY}}"},
                    "query": {"q": "{{query}}"},
                    "result_path": "data.items",
                    "mode": "list",
                    "fields": {"id": "id", "title": "name", "url": "path|abs"},
                }},
                {"transform": {"results": "$.items"}},
            ]},
        },
    })


def test_api_call_maps_json_and_runs_driverless(monkeypatch):
    captured = {}

    def fake_fetch(step, ctx, timeout=20.0):
        captured["headers"] = {
            k: steps.render_template(v, ctx) for k, v in step.headers.items()
            if not steps.has_missing_env(v, ctx)
        }
        return {"data": {"items": [
            {"id": 1, "name": "Alpha", "path": "/a"},
            {"id": 2, "name": "Beta", "path": "/b"},
        ]}}

    monkeypatch.setattr(steps, "http_fetch", fake_fetch)
    monkeypatch.delenv("FAKE_KEY", raising=False)

    ex = Executor(registry=load_registry())
    ex.register_profile(_profile())
    # api-only workflow: no driver, no driver_factory needed
    res = ex.execute("fakeapi", "search", {"query": "x"})
    assert res.ok, res.error
    assert [r["title"] for r in res.data["results"]] == ["Alpha", "Beta"]
    assert res.data["results"][0]["id"] == "1"          # int coerced to str
    assert res.data["results"][0]["url"] == "https://api.example/a"  # |abs applied
    # FAKE_KEY unset -> auth header dropped, not sent as "Bearer "
    assert "Authorization" not in captured["headers"]


def test_api_call_includes_secret_when_set(monkeypatch):
    seen = {}

    def fake_fetch(step, ctx, timeout=20.0):
        seen["auth"] = None
        for k, v in step.headers.items():
            if not steps.has_missing_env(v, ctx):
                seen["auth"] = steps.render_template(v, ctx)
        return {"data": {"items": []}}

    monkeypatch.setattr(steps, "http_fetch", fake_fetch)
    monkeypatch.setenv("FAKE_KEY", "s3cret")

    ex = Executor(registry=load_registry())
    ex.register_profile(_profile())
    ex.execute("fakeapi", "search", {"query": "x"})
    assert seen["auth"] == "Bearer s3cret"


def test_has_missing_env(monkeypatch):
    monkeypatch.delenv("NOPE", raising=False)
    monkeypatch.setenv("YEP", "1")
    assert steps.has_missing_env("Bearer {{env.NOPE}}", {"env": {}})
    assert not steps.has_missing_env("Bearer {{env.YEP}}", {"env": {"YEP": "1"}})
    assert not steps.has_missing_env("no templates here", {"env": {}})
