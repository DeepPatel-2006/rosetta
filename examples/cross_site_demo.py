"""Acceptance demo: the same canonical action on two different sites returns
identically-shaped, schema-valid output despite different workflows.

Run live (needs Playwright browsers installed):
    python examples/cross_site_demo.py

It calls `search` on both books.toscrape.com and quotes.toscrape.com through the
Executor and validates both results against the one canonical `search` schema.
"""
from rosetta.executor.browser import playwright_driver
from rosetta.executor.runtime import Executor
from rosetta.registry import load_registry


def main() -> None:
    registry = load_registry()
    schema = registry["search"].output_model
    ex = Executor(registry=registry, driver_factory=playwright_driver)

    for site in ("books_toscrape", "quotes_toscrape"):
        res = ex.execute(site, "search", {"query": "anything", "limit": 5})
        assert res.ok, f"{site}: {res.error}"
        # Both validate against the SAME schema - that's the whole point.
        schema.model_validate(res.data)
        n = len(res.data["results"])
        first = res.data["results"][0]["title"][:60] if n else "(none)"
        print(f"{site:18} search -> {n} results, first: {first!r}")

    print("\nBoth results validated against the identical canonical `search` schema.")


if __name__ == "__main__":
    main()
