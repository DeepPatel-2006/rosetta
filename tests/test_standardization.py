"""Phase 4 - the standardization rule, enforced structurally.

1. Cross-site uniformity: the SAME canonical action on TWO structurally different
   sites returns objects of IDENTICAL shape, both validating against the SAME
   canonical output schema - despite completely different underlying workflows.
2. Semantic matching: a differently-named discovered capability is remapped onto
   the existing canonical action instead of minting a near-duplicate.
3. New-action proposals are routed to a review queue, never silently added to the
   registry.
"""
import tempfile

from conftest import StaticDriver

from rosetta.executor.runtime import Executor
from rosetta.registry import load_registry
from rosetta.profiler.crawler import PageObservation
from rosetta.profiler.mapper import ActionProposal, MockMapper
from rosetta.profiler.semantic import match_action
from rosetta.profiler.service import profile_site, registry_vocab


WIDGETS_LOOKUP = ActionProposal(
    action_name="lookup_item",
    workflow=[
        {"navigate": "{{item_id}}"},
        {"extract": {"selector": "section.detail", "mode": "single",
                     "fields": {"title": "span.heading", "price": "em.cost"}}},
        {"transform": {"item": {
            "id": "{{item_id}}", "title": "$.title", "price": "$.price",
            "url": "{{item_id}}", "attributes": {}}}},
    ],
)


def test_cross_site_uniformity(books_pages, widgets_pages):
    """The headline acceptance demo, run offline."""
    registry = load_registry()
    output_model = registry["lookup_item"].output_model

    with tempfile.TemporaryDirectory() as tmp:
        # Site A: the hand-written books profile (different DOM, different workflow)
        import shutil, pathlib
        src = pathlib.Path(__file__).resolve().parents[1] / "profiles" / "books_toscrape.yaml"
        shutil.copy(src, pathlib.Path(tmp) / "books_toscrape.yaml")

        # Site B: profiled from scratch with a different DOM shape
        profile_site(
            "https://widgets.example/catalog",
            MockMapper([WIDGETS_LOOKUP]),
            registry=registry,
            driver=StaticDriver(widgets_pages),
            observation=PageObservation(url="https://widgets.example/catalog",
                                        title="Widgets", a11y_summary=""),
            base_url="https://widgets.example",
            site_name="widgets",
            samples={"lookup_item": {"item_id": "https://widgets.example/p/100"}},
            profiles_dir=tmp,
        )

        ex = Executor(registry=registry, profiles_dir=tmp)

        a = ex.execute("books_toscrape", "lookup_item",
                       {"item_id": "https://books.toscrape.com/catalogue/a_1/index.html"},
                       driver=StaticDriver(books_pages))
        b = ex.execute("widgets", "lookup_item",
                       {"item_id": "https://widgets.example/p/100"},
                       driver=StaticDriver(widgets_pages))

        assert a.ok and b.ok, (a.error, b.error)

        # Both outputs validate against the SAME canonical schema...
        va = output_model.model_validate(a.data)
        vb = output_model.model_validate(b.data)
        # ...and have identical shape (same keys at every level).
        assert set(va.item.model_dump()) == set(vb.item.model_dump())
        assert a.data["item"]["title"] == "Book Alpha"
        assert b.data["item"]["title"] == "Widget One"


def test_semantic_match_remaps_near_duplicate():
    registry = load_registry()
    vocab = registry_vocab()
    # "find_products" is not a canonical name, but semantically it's `search`
    matched, score = match_action("find_products", "search the product catalog",
                                  registry, vocab)
    assert matched == "search", (matched, score)

    # genuinely novel capability matches nothing
    matched, score = match_action("solve_captcha", "defeat the bot challenge",
                                  registry, vocab)
    assert matched is None


def test_new_action_proposal_does_not_touch_registry(widgets_pages):
    registry = load_registry()
    before = set(registry.names())
    with tempfile.TemporaryDirectory() as tmp:
        res = profile_site(
            "https://widgets.example/catalog",
            MockMapper([ActionProposal(
                action_name="track_shipment", is_new=True,
                new_action_spec={"description": "track a parcel by tracking number"},
                workflow=[{"navigate": "x"}],
            )]),
            registry=registry,
            driver=StaticDriver(widgets_pages),
            observation=PageObservation(url="https://widgets.example/catalog",
                                        title="W", a11y_summary=""),
            base_url="https://widgets.example", site_name="widgets",
            profiles_dir=tmp, write=False,
        )
        # routed to review, registry untouched
        assert any(p.action_name == "track_shipment" for p in res.review_queue)
    assert set(load_registry().names()) == before
