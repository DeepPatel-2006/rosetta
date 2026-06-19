"""Visits a URL and collects a simple description of the page.

The description (a PageObservation) is what we hand to the AI mapper. It holds
the page title, a short outline of the page, some repeated "card" groups with
guessed CSS selectors, any forms, and some links. Playwright is imported inside
crawl() so a browser is only needed when we actually crawl.
"""
from __future__ import annotations

from urllib.parse import urlparse

# A browser-like user agent, so sites don't reject the default headless one.
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)


class PageObservation:
    def __init__(self, url, title, a11y_summary="", repeating_groups=None,
                 forms=None, links=None):
        self.url = url
        self.title = title
        self.a11y_summary = a11y_summary
        self.repeating_groups = repeating_groups or []
        self.forms = forms or []
        self.links = links or []

    def site_slug(self):
        """Make a short site name from the URL, e.g. 'books_toscrape'."""
        host = urlparse(self.url).netloc or "site"
        host = host.split(":")[0]
        parts = []
        for part in host.split("."):
            if part not in ("www", "com", "org", "net", "io"):
                parts.append(part)
        if parts:
            return "_".join(parts)
        return host.replace(".", "_")

    def to_prompt_dict(self):
        """The plain dict we send to the AI mapper."""
        return {
            "url": self.url,
            "title": self.title,
            "accessibility_outline": self.a11y_summary,
            "repeating_groups": self.repeating_groups,
            "forms": self.forms,
            "nav_links": self.links[:25],
        }


# A small script that runs inside the page to find repeated "card" groups,
# forms, and links. It is JavaScript, sent as a string to the browser.
PAGE_SCRIPT = r"""
() => {
  function cssPath(el) {
    if (!el || el.nodeType !== 1) return null;
    if (el.id) return el.tagName.toLowerCase() + '#' + el.id;
    let sel = el.tagName.toLowerCase();
    if (el.className && typeof el.className === 'string') {
      const cls = el.className.trim().split(/\s+/).slice(0, 2).filter(Boolean);
      if (cls.length) sel += '.' + cls.join('.');
    }
    return sel;
  }

  const counts = {};
  document.querySelectorAll('body *').forEach(el => {
    const key = cssPath(el);
    if (!key) return;
    (counts[key] = counts[key] || []).push(el);
  });
  const groups = Object.entries(counts)
    .filter(([k, els]) => els.length >= 3 && k.includes('.'))
    .sort((a, b) => b[1].length - a[1].length)
    .slice(0, 4)
    .map(([selector, els]) => {
      const sample = els[0];
      const link = sample.querySelector('a');
      const fields = {};
      if (link) {
        fields.url = (link.tagName.toLowerCase()) + '@href';
        const t = (link.getAttribute('title') || link.textContent || '').trim();
        if (t) fields.title = link.tagName.toLowerCase() + (link.getAttribute('title') ? '@title' : '');
      }
      const heading = sample.querySelector('h1,h2,h3,h4');
      if (heading && !fields.title) fields.title = heading.tagName.toLowerCase();
      return {
        selector,
        count: els.length,
        sample_text: (sample.textContent || '').trim().slice(0, 120),
        candidate_fields: fields,
      };
    });

  const forms = Array.from(document.querySelectorAll('form')).slice(0, 5).map(f => ({
    selector: cssPath(f),
    action: f.getAttribute('action') || '',
    inputs: Array.from(f.querySelectorAll('input,select,textarea')).slice(0, 10).map(i => ({
      name: i.getAttribute('name') || '',
      type: i.getAttribute('type') || i.tagName.toLowerCase(),
      selector: i.getAttribute('name')
        ? i.tagName.toLowerCase() + '[name="' + i.getAttribute('name') + '"]'
        : cssPath(i),
    })),
    submit: (() => {
      const b = f.querySelector('button,[type=submit]');
      return b ? cssPath(b) : null;
    })(),
  }));

  const links = Array.from(document.querySelectorAll('a[href]')).slice(0, 40).map(a => ({
    text: (a.textContent || '').trim().slice(0, 60),
    href: a.getAttribute('href'),
  }));

  return {groups, forms, links};
}
"""


def summarize_accessibility(node, depth=0, lines=None, max_lines=60):
    """Turn the browser's accessibility tree into a short indented outline."""
    if lines is None:
        lines = []
    if node is None or len(lines) >= max_lines:
        return lines

    role = node.get("role", "")
    name = (node.get("name") or "").strip()
    if role and role not in ("generic", "none", "InlineTextBox"):
        label = "  " * depth + "- " + role
        if name:
            label += ": " + name[:60]
        lines.append(label)
        depth += 1

    for child in node.get("children") or []:
        summarize_accessibility(child, depth, lines, max_lines)
        if len(lines) >= max_lines:
            break
    return lines


def crawl(url, timeout_ms=15000):
    """Load the page and return a PageObservation."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            context = browser.new_context(
                user_agent=USER_AGENT, locale="en-US",
                viewport={"width": 1280, "height": 800},
            )
            page = context.new_page()
            page.goto(url, timeout=timeout_ms, wait_until="domcontentloaded")
            title = page.title()

            # The accessibility snapshot may be missing in newer Playwright; if
            # so, we just skip the outline (the JS below still runs).
            a11y_summary = ""
            try:
                snapshot = page.accessibility.snapshot() or {}
                a11y_summary = "\n".join(summarize_accessibility(snapshot))
            except Exception:
                pass

            page.wait_for_timeout(1500)  # let any JavaScript finish loading
            data = page.evaluate(PAGE_SCRIPT)
        finally:
            browser.close()

    return PageObservation(
        url=url,
        title=title,
        a11y_summary=a11y_summary,
        repeating_groups=data.get("groups", []),
        forms=data.get("forms", []),
        links=data.get("links", []),
    )
