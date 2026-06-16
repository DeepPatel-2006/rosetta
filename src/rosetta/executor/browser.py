"""The real driver, backed by a headless browser (Playwright).

Playwright is only imported inside the functions here, so the rest of Rosetta
(and the tests) never need a browser installed unless a real page is loaded.
"""
from __future__ import annotations

import time
from contextlib import contextmanager

# A normal desktop browser user agent. Some sites reject the default headless
# one. This just avoids being turned away for looking unusual; it is not a way
# to get around bot protection.
DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)


def retry(action, attempts=3, base_delay=0.6):
    """Run action(); if it fails, wait a bit and try again a few times."""
    last_error = None
    for attempt in range(attempts):
        try:
            return action()
        except Exception as error:
            last_error = error
            if attempt < attempts - 1:
                time.sleep(base_delay * (2 ** attempt))
    raise last_error


class BrowserElement:
    """Wraps one element on the page so steps.py can read text/attributes."""

    def __init__(self, handle):
        self._handle = handle

    def select_text(self, css):
        if css == ":scope":
            target = self._handle
        else:
            target = self._handle.query_selector(css)
        if target is None:
            return None
        text = target.inner_text()
        if text is None:
            return None
        return text.strip()

    def select_attr(self, css, attr):
        if css == ":scope":
            target = self._handle
        else:
            target = self._handle.query_selector(css)
        if target is None:
            return None
        return target.get_attribute(attr)


class PlaywrightDriver:
    """Drives one browser page. Matches the methods steps.py expects."""

    def __init__(self, page, timeout_ms=15000):
        self._page = page
        self._timeout = timeout_ms

    def goto(self, url):
        retry(lambda: self._page.goto(url, timeout=self._timeout, wait_until="domcontentloaded"))

    def fill(self, selector, value):
        retry(lambda: self._page.fill(selector, value, timeout=self._timeout))

    def click(self, selector):
        retry(lambda: self._page.click(selector, timeout=self._timeout))

    def press(self, selector, key):
        self._page.press(selector, key, timeout=self._timeout)

    def wait_for_selector(self, selector):
        retry(lambda: self._page.wait_for_selector(selector, timeout=self._timeout))

    def wait_for_load_state(self, state):
        self._page.wait_for_load_state(state, timeout=self._timeout)

    def query_all(self, selector):
        elements = []
        for handle in self._page.query_selector_all(selector):
            elements.append(BrowserElement(handle))
        return elements

    def query_one(self, selector):
        handle = self._page.query_selector(selector)
        if handle is None:
            return None
        return BrowserElement(handle)


# The @contextmanager decorator below lets this function be used in a "with"
# block, like this:
#
#     with playwright_driver("https://example.com") as driver:
#         driver.goto(...)      # everything BEFORE the yield has run by now
#     # when the block ends, the code AFTER the yield runs (the browser closes)
#
# So "yield driver" hands the driver to the with-block, and the "finally" makes
# sure the browser is always closed afterward, even if an error happened.
@contextmanager
def playwright_driver(base_url, headless=True, user_agent=DEFAULT_USER_AGENT):
    """Open a browser for a single run, then close it.

    Use it as: Executor(driver_factory=playwright_driver)
    """
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=headless)
        try:
            context = browser.new_context(
                user_agent=user_agent,
                locale="en-US",
                viewport={"width": 1280, "height": 800},
            )
            page = context.new_page()
            yield PlaywrightDriver(page)
        finally:
            browser.close()


class PersistentBrowser:
    """Opens one browser and reuses it for many runs.

    Opening a browser is slow (a second or two), so when we do many runs in a
    row we keep the browser open and just make a fresh page each time. Call
    close() when finished (or use it in a "with" block).
    """

    def __init__(self, headless=True, user_agent=DEFAULT_USER_AGENT):
        self._headless = headless
        self._user_agent = user_agent
        self._playwright = None
        self._browser = None

    def _open_if_needed(self):
        if self._browser is None:
            from playwright.sync_api import sync_playwright
            self._playwright = sync_playwright().start()
            self._browser = self._playwright.chromium.launch(headless=self._headless)
        return self._browser

    @contextmanager
    def page(self, base_url):
        browser = self._open_if_needed()
        context = browser.new_context(
            user_agent=self._user_agent,
            locale="en-US",
            viewport={"width": 1280, "height": 800},
        )
        try:
            yield PlaywrightDriver(context.new_page())
        finally:
            context.close()

    def close(self):
        if self._browser is not None:
            try:
                self._browser.close()
            finally:
                if self._playwright is not None:
                    self._playwright.stop()
                self._browser = None
                self._playwright = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
