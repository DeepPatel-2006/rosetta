"""How each kind of step actually runs, plus the small helpers it needs.

This file does not import a browser or an AI library at the top. It talks to a
"driver" object that knows how to click and read a page. The real driver uses a
browser (see browser.py); the tests use a simple fake driver. That keeps this
logic easy to test.
"""
from __future__ import annotations

import json
import re
import urllib.request
from urllib.parse import urlencode, urljoin

from ..models import (
    ApiCallStep,
    ClickStep,
    ExtractStep,
    FillStep,
    NavigateStep,
    PaginateStep,
    PressStep,
    TransformStep,
    WaitForStep,
)

# A browser-like user agent for API calls, so servers don't reject us.
API_USER_AGENT = "Mozilla/5.0 (compatible; Rosetta/0.1; +https://example.invalid/rosetta)"

# Matches {{ something }} inside a string.
TEMPLATE_PATTERN = re.compile(r"\{\{\s*([\w.]+)\s*\}\}")

# Matches the first number in a piece of text.
NUMBER_PATTERN = re.compile(r"-?\d+(?:[.,]\d+)?")


# ===== Driver interface =====
# These two classes just document the methods a driver must have. The real
# drivers (browser and test) provide their own versions; they do not need to
# inherit from these.


class Element:
    def select_text(self, css):
        raise NotImplementedError

    def select_attr(self, css, attr):
        raise NotImplementedError


class PageDriver:
    def goto(self, url):
        raise NotImplementedError

    def fill(self, selector, value):
        raise NotImplementedError

    def click(self, selector):
        raise NotImplementedError

    def press(self, selector, key):
        raise NotImplementedError

    def wait_for_selector(self, selector):
        raise NotImplementedError

    def wait_for_load_state(self, state):
        raise NotImplementedError

    def query_all(self, selector):
        raise NotImplementedError

    def query_one(self, selector):
        raise NotImplementedError


# ===== Templating: filling {{name}} placeholders =====


def look_up(obj, path):
    """Follow a dotted path like "a.b.0" through dicts and lists."""
    current = obj
    if not path:
        return current
    for part in path.split("."):
        if isinstance(current, dict):
            current = current.get(part)
        elif isinstance(current, list) and part.lstrip("-").isdigit():
            index = int(part)
            if -len(current) <= index < len(current):
                current = current[index]
            else:
                current = None
        else:
            current = getattr(current, part, None)
    return current


def render_template(value, ctx):
    """Replace {{name}} placeholders in a string using values from ctx.

    If the whole string is one placeholder, we return the real value (which may
    be a number), not a string. Missing values become an empty string.
    """
    if not isinstance(value, str):
        return value

    whole = TEMPLATE_PATTERN.fullmatch(value.strip())
    if whole:
        return look_up(ctx, whole.group(1))

    def replace(match):
        found = look_up(ctx, match.group(1))
        if found is None:
            return ""
        return str(found)

    return TEMPLATE_PATTERN.sub(replace, value)


def resolve_value(value, ctx, scratch):
    """Work out one value in a transform's mapping.

    "$.path" reads from the extracted data; "{{tpl}}" fills placeholders; dicts
    and lists are handled piece by piece; anything else is used as-is.
    """
    if isinstance(value, str):
        if value.startswith("$."):
            return look_up(scratch, value[2:])
        return render_template(value, ctx)

    if isinstance(value, dict):
        result = {}
        for key in value:
            result[key] = resolve_value(value[key], ctx, scratch)
        return result

    if isinstance(value, list):
        result = []
        for item in value:
            result.append(resolve_value(item, ctx, scratch))
        return result

    return value


# ===== Turning selector strings into values =====


def apply_modifiers(value, mods, ctx):
    """Clean up an extracted value. mods is a list like ["trim", "abs"]."""
    if value is None:
        return None
    for mod in mods:
        mod = mod.strip()
        if mod == "trim":
            value = value.strip()
        elif mod == "collapse":
            value = re.sub(r"\s+", " ", value).strip()
        elif mod == "firstline":
            if value:
                value = value.splitlines()[0].strip()
        elif mod == "lower":
            value = value.lower()
        elif mod == "upper":
            value = value.upper()
        elif mod == "number":
            match = NUMBER_PATTERN.search(value)
            if match:
                value = match.group(0)
        elif mod == "abs":
            # Turn a relative link into a full URL.
            base = ctx.get("current_url") or ctx.get("base_url", "")
            value = urljoin(base, value)
        elif mod.startswith("prepend:"):
            value = mod[len("prepend:"):] + value
        elif mod.startswith("append:"):
            value = value + mod[len("append:"):]
        # Any modifier we don't recognize is simply ignored.
    return value


def split_modifiers(mod_string):
    """Turn "trim|abs" into ["trim", "abs"], dropping empty pieces."""
    mods = []
    if mod_string:
        for piece in mod_string.split("|"):
            if piece:
                mods.append(piece)
    return mods


def extract_field(element, spec, ctx):
    """Read one field from a page element using a selector like "h3 a@href|abs"."""
    selector, _, mod_string = spec.partition("|")
    css, _, attr = selector.partition("@")
    css = css.strip()
    if css == "" or css == ".":
        css = ":scope"  # means "this element itself"

    if attr:
        raw = element.select_attr(css, attr.strip())
    else:
        raw = element.select_text(css)

    return apply_modifiers(raw, split_modifiers(mod_string), ctx)


def extract_one(element, fields, ctx):
    """Read every field from one element into a dict."""
    row = {}
    for name in fields:
        row[name] = extract_field(element, fields[name], ctx)
    return row


# ===== Running steps that use the browser =====


def resolve_limit(limit, ctx):
    """Turn a limit (a number or a "{{limit}}" placeholder) into an int or None."""
    if limit is None:
        return None
    if isinstance(limit, str):
        value = render_template(limit, ctx)
    else:
        value = limit
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def run_extract(driver, step, ctx, scratch):
    """Run an extract step and store the result in scratch."""
    if step.mode == "list":
        elements = driver.query_all(step.selector)
        limit = resolve_limit(step.limit, ctx)
        if limit is not None:
            elements = elements[:limit]

        if "items" not in scratch:
            scratch["items"] = []
        for element in elements:
            scratch["items"].append(extract_one(element, step.fields, ctx))
    else:
        element = driver.query_one(step.selector)
        if element is not None:
            row = extract_one(element, step.fields, ctx)
            for key in row:
                scratch[key] = row[key]


# ===== Running an API-call step (no browser needed) =====


def has_missing_env(template, ctx):
    """True if the template needs an environment variable that isn't set."""
    env = ctx.get("env") or {}
    for match in TEMPLATE_PATTERN.finditer(template):
        path = match.group(1)
        if path.startswith("env.") and not env.get(path[4:]):
            return True
    return False


def http_fetch(step, ctx, timeout=20.0):
    """Make the HTTP request described by an api_call step and return the JSON."""
    url = render_template(step.url, ctx)

    # Build the query string, skipping anything that needs a missing API key.
    query = {}
    for key in step.query:
        value = step.query[key]
        if isinstance(value, str) and has_missing_env(value, ctx):
            continue
        if isinstance(value, str):
            value = render_template(value, ctx)
        if value is not None and value != "":
            query[key] = value
    if query:
        joiner = "&" if "?" in url else "?"
        url = url + joiner + urlencode(query)

    # Build the headers, again skipping ones that need a missing API key.
    headers = {"User-Agent": API_USER_AGENT, "Accept": "application/json"}
    for key in step.headers:
        value = step.headers[key]
        if isinstance(value, str) and has_missing_env(value, ctx):
            continue
        if isinstance(value, str):
            headers[key] = str(render_template(value, ctx))
        else:
            headers[key] = str(value)

    # Build the request body for POST requests.
    data = None
    if step.body is not None:
        body = {}
        for key in step.body:
            value = step.body[key]
            if isinstance(value, str):
                value = render_template(value, ctx)
            body[key] = value
        data = json.dumps(body).encode("utf-8")
        if "Content-Type" not in headers:
            headers["Content-Type"] = "application/json"

    request = urllib.request.Request(url, data=data, headers=headers, method=step.method)
    response = urllib.request.urlopen(request, timeout=timeout)
    text = response.read().decode("utf-8")
    return json.loads(text)


def json_field(element, spec, ctx):
    """Read one field out of a JSON value using "path|modifiers"."""
    path, _, mod_string = spec.partition("|")
    value = look_up(element, path.strip())

    # The canonical output wants strings, so turn numbers into strings.
    if value is not None and not isinstance(value, str):
        if isinstance(value, (list, dict)):
            value = json.dumps(value)
        else:
            value = str(value)

    return apply_modifiers(value, split_modifiers(mod_string), ctx)


def run_api_call(step, ctx, scratch):
    """Run an api_call step and store the mapped data in scratch."""
    payload = http_fetch(step, ctx)

    if step.result_path:
        target = look_up(payload, step.result_path)
    else:
        target = payload

    if step.mode == "list":
        rows = target if isinstance(target, list) else []
        limit = resolve_limit(step.limit, ctx)
        if limit is not None:
            rows = rows[:limit]

        if "items" not in scratch:
            scratch["items"] = []
        for item in rows:
            row = {}
            for name in step.fields:
                row[name] = json_field(item, step.fields[name], ctx)
            scratch["items"].append(row)
    else:
        for name in step.fields:
            scratch[name] = json_field(target, step.fields[name], ctx)


# ===== The main dispatcher: run one step of any kind =====


def run_step(driver, step, steps, ctx, scratch, output):
    """Run a single step. Which branch runs depends on the step's type."""
    if isinstance(step, NavigateStep):
        target = render_template(step.url, ctx)
        driver.goto(target)
        ctx["current_url"] = target  # remember where we are, for the "abs" modifier

    elif isinstance(step, FillStep):
        driver.fill(step.selector, str(render_template(step.value, ctx)))

    elif isinstance(step, ClickStep):
        driver.click(step.selector)

    elif isinstance(step, PressStep):
        driver.press(step.selector, step.key)

    elif isinstance(step, WaitForStep):
        if step.selector:
            driver.wait_for_selector(step.selector)
        elif step.state:
            driver.wait_for_load_state(step.state)

    elif isinstance(step, ApiCallStep):
        run_api_call(step, ctx, scratch)

    elif isinstance(step, ExtractStep):
        run_extract(driver, step, ctx, scratch)

    elif isinstance(step, PaginateStep):
        extract = steps[step.repeat_extract]
        pages = 1
        while pages < step.max_pages:
            if driver.query_one(step.next_selector) is None:
                break
            driver.click(step.next_selector)
            run_extract(driver, extract, ctx, scratch)
            pages += 1

    elif isinstance(step, TransformStep):
        for key in step.mapping:
            output[key] = resolve_value(step.mapping[key], ctx, scratch)

    else:
        raise ValueError("Cannot run step: " + repr(step))
