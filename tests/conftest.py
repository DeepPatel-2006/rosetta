"""Offline test harness: a static-HTML PageDriver backed by BeautifulSoup.

This lets the full Executor (templating, extraction grammar, transform, schema
validation) be exercised with zero network and zero browser, against canned
pages keyed by URL. The real runs use the Playwright driver instead.
"""
from __future__ import annotations

from contextlib import contextmanager
from typing import Dict, List, Optional

import pytest
from bs4 import BeautifulSoup


class _BSElement:
    def __init__(self, tag):
        self._tag = tag

    def select_text(self, css: str) -> Optional[str]:
        target = self._tag if css == ":scope" else self._tag.select_one(css)
        if target is None:
            return None
        return target.get_text(strip=True)

    def select_attr(self, css: str, attr: str) -> Optional[str]:
        target = self._tag if css == ":scope" else self._tag.select_one(css)
        if target is None:
            return None
        return target.get(attr)


class StaticDriver:
    """Serves canned HTML keyed by exact URL; navigation just swaps the page."""

    def __init__(self, pages: Dict[str, str]):
        self._pages = pages
        self._soup: Optional[BeautifulSoup] = None

    def goto(self, url: str) -> None:
        html = self._pages.get(url)
        if html is None:
            raise AssertionError(f"StaticDriver has no canned page for {url!r}")
        self._soup = BeautifulSoup(html, "html.parser")

    def fill(self, selector: str, value: str) -> None:  # no-op for static pages
        pass

    def click(self, selector: str) -> None:  # no-op
        pass

    def press(self, selector: str, key: str) -> None:  # no-op
        pass

    def wait_for_selector(self, selector: str) -> None:
        pass

    def wait_for_load_state(self, state: str) -> None:
        pass

    def _root(self):
        assert self._soup is not None, "navigate first"
        return self._soup

    def query_all(self, selector: str) -> List[_BSElement]:
        return [_BSElement(t) for t in self._root().select(selector)]

    def query_one(self, selector: str) -> Optional[_BSElement]:
        t = self._root().select_one(selector)
        return _BSElement(t) if t is not None else None


# --- canned pages for two structurally different "sites" ------------------- #

BOOKS_LISTING = """
<html><body>
  <article class="product_pod">
    <h3><a href="https://books.toscrape.com/catalogue/a_1/index.html" title="Book Alpha">Book A</a></h3>
    <p class="price_color">£10.00</p>
  </article>
  <article class="product_pod">
    <h3><a href="https://books.toscrape.com/catalogue/b_2/index.html" title="Book Beta">Book B</a></h3>
    <p class="price_color">£12.50</p>
  </article>
</body></html>
"""

BOOKS_ITEM = """
<html><body>
  <div class="product_main">
    <h1>Book Alpha</h1>
    <p class="price_color">£10.00</p>
  </div>
  <div id="product_description"></div>
  <p>A thrilling tale.</p>
</body></html>
"""

# A completely different DOM shape exposing the SAME canonical capabilities.
WIDGETS_LISTING = """
<html><body>
  <ul id="catalog">
    <li class="card" data-sku="W-100">
      <a class="name" href="/p/100">Widget One</a>
      <span class="cost">$5</span>
    </li>
    <li class="card" data-sku="W-200">
      <a class="name" href="/p/200">Widget Two</a>
      <span class="cost">$9</span>
    </li>
  </ul>
</body></html>
"""

WIDGETS_ITEM = """
<html><body>
  <section class="detail">
    <span class="heading">Widget One</span>
    <em class="cost">$5</em>
  </section>
</body></html>
"""


@pytest.fixture
def books_pages():
    return {
        "https://books.toscrape.com/catalogue/page-1.html": BOOKS_LISTING,
        "https://books.toscrape.com/catalogue/a_1/index.html": BOOKS_ITEM,
    }


@pytest.fixture
def widgets_pages():
    return {
        "https://widgets.example/catalog": WIDGETS_LISTING,
        "https://widgets.example/p/100": WIDGETS_ITEM,
    }


@contextmanager
def static_factory(pages: Dict[str, str]):
    """Build a driver_factory closure bound to a page set."""

    @contextmanager
    def factory(base_url: str):
        yield StaticDriver(pages)

    return factory
