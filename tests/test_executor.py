"""Phase 1 - the Executor runs canonical actions end-to-end with input
validation and output normalization, using the real books_toscrape profile and
the offline static driver."""
from conftest import StaticDriver

from rosetta.executor.runtime import Executor


def test_search_end_to_end(books_pages):
    ex = Executor()
    res = ex.execute(
        "books_toscrape", "search", {"query": "anything"},
        driver=StaticDriver(books_pages),
    )
    assert res.ok, res.error
    # validated against the canonical search OUTPUT schema
    results = res.data["results"]
    assert len(results) == 2
    assert results[0] == {
        "id": "https://books.toscrape.com/catalogue/a_1/index.html",
        "title": "Book Alpha",
        "url": "https://books.toscrape.com/catalogue/a_1/index.html",
    }


def test_lookup_item_end_to_end(books_pages):
    ex = Executor()
    url = "https://books.toscrape.com/catalogue/a_1/index.html"
    res = ex.execute(
        "books_toscrape", "lookup_item", {"item_id": url},
        driver=StaticDriver(books_pages),
    )
    assert res.ok, res.error
    item = res.data["item"]
    assert item["id"] == url
    assert item["title"] == "Book Alpha"
    assert item["price"] == "£10.00"
    assert item["attributes"] == {}


def test_input_validation_rejects_bad_params(books_pages):
    ex = Executor()
    res = ex.execute(
        "books_toscrape", "search", {"limit": 3},  # missing required query
        driver=StaticDriver(books_pages),
    )
    assert not res.ok
    assert "input" in res.error


def test_unsupported_action_for_site(books_pages):
    ex = Executor()
    res = ex.execute(
        "books_toscrape", "add_to_cart", {"item_id": "x"},
        driver=StaticDriver(books_pages),
    )
    assert not res.ok
    assert "does not support" in res.error


def test_noncanonical_action_rejected(books_pages):
    ex = Executor()
    res = ex.execute(
        "books_toscrape", "frobnicate", {},
        driver=StaticDriver(books_pages),
    )
    assert not res.ok
    assert "Unknown canonical action" in res.error
