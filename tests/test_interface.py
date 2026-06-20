"""Phase 3 - the agent-facing facade (used by both MCP server and CLI) exposes
list_actions / list_capabilities / execute consistently. Offline."""
import json

from conftest import StaticDriver

from rosetta.interface.service import RosettaService
from rosetta.interface import cli


def test_list_actions_and_capabilities():
    svc = RosettaService(use_browser=False)
    names = {a["name"] for a in svc.list_actions()}
    assert {"search", "lookup_item"}.issubset(names)
    # canonical actions carry JSON schemas for the agent
    search = next(a for a in svc.list_actions() if a["name"] == "search")
    assert "query" in search["input_schema"]["properties"]

    cap = svc.list_capabilities("books_toscrape")
    assert "search" in cap["actions"]
    assert cap["base_url"].startswith("https://books.toscrape.com")


def test_execute_via_facade(books_pages):
    svc = RosettaService(use_browser=False)
    # facade delegates to the executor; inject the offline driver directly
    res = svc.executor.execute(
        "books_toscrape", "search", {"query": "x"}, driver=StaticDriver(books_pages)
    )
    assert res.ok
    assert len(res.data["results"]) == 2


def test_cli_actions_and_capabilities(capsys):
    assert cli.main(["actions"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert any(a["name"] == "lookup_item" for a in out)

    assert cli.main(["capabilities", "books_toscrape"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert "search" in out["actions"]
