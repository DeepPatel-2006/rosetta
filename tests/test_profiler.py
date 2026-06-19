"""Phase 2 - the Profiler maps a crawled page onto canonical actions, validates
proposed workflows by dry-running them, discards what fails, and emits a profile.
Runs fully offline with a MockMapper + the static driver."""
import tempfile
from pathlib import Path

from conftest import StaticDriver

from rosetta.profiler.crawler import PageObservation
from rosetta.profiler.mapper import ActionProposal, MockMapper
from rosetta.profiler.service import profile_site
from rosetta.executor.runtime import Executor
from rosetta.registry import load_registry


def _widgets_observation():
    return PageObservation(
        url="https://widgets.example/catalog",
        title="Widgets",
        a11y_summary="- list\n  - link: Widget One",
        repeating_groups=[{"selector": "li.card", "count": 2}],
    )


def _proposals():
    return [
        # valid: maps onto canonical 'search'
        ActionProposal(
            action_name="search",
            workflow=[
                {"navigate": "https://widgets.example/catalog"},
                {"extract": {
                    "selector": "li.card", "mode": "list",
                    "fields": {"id": "a.name@href", "title": "a.name", "url": "a.name@href"},
                }},
                {"transform": {"results": "$.items"}},
            ],
            reason="catalog listing emulates search",
        ),
        # valid: maps onto canonical 'lookup_item'
        ActionProposal(
            action_name="lookup_item",
            workflow=[
                {"navigate": "{{item_id}}"},
                {"extract": {
                    "selector": "section.detail", "mode": "single",
                    "fields": {"title": "span.heading", "price": "em.cost"},
                }},
                {"transform": {"item": {
                    "id": "{{item_id}}", "title": "$.title", "price": "$.price",
                    "url": "{{item_id}}", "attributes": {},
                }}},
            ],
        ),
        # broken: selector yields nothing -> output won't validate -> rejected
        ActionProposal(
            action_name="get_details",
            workflow=[
                {"navigate": "https://widgets.example/p/100"},
                {"extract": {"selector": ".does-not-exist", "mode": "single",
                             "fields": {"title": "h9"}}},
                {"transform": {"title": "$.title", "text": "$.text", "metadata": {}}},
            ],
        ),
        # new action proposal -> goes to review queue, never auto-used
        ActionProposal(
            action_name="compare_prices", is_new=True,
            new_action_spec={"description": "compare prices across items"},
            workflow=[{"navigate": "x"}],
        ),
    ]


def test_profile_site_offline(widgets_pages):
    with tempfile.TemporaryDirectory() as tmp:
        result = profile_site(
            "https://widgets.example/catalog",
            MockMapper(_proposals()),
            driver=StaticDriver(widgets_pages),
            observation=_widgets_observation(),
            base_url="https://widgets.example",
            site_name="widgets",
            samples={"lookup_item": {"item_id": "https://widgets.example/p/100"}},
            profiles_dir=tmp,
        )

        # only the two valid actions survived validation
        assert set(result.capabilities()) == {"search", "lookup_item"}
        # broken get_details was rejected
        assert any(r["action"] == "get_details" for r in result.validation.rejected)
        # new action was routed to review, not used
        assert [p.action_name for p in result.review_queue] == ["compare_prices"]

        # the YAML was written and round-trips back into a runnable profile
        assert result.yaml_path and Path(result.yaml_path).exists()
        ex = Executor(registry=load_registry(), profiles_dir=tmp)
        res = ex.execute("widgets", "search", {"query": "anything"},
                         driver=StaticDriver(widgets_pages))
        assert res.ok, res.error
        assert res.data["results"][0]["title"] == "Widget One"
