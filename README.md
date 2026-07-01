# Rosetta — a Rosetta Stone for web actions

[![tests](https://github.com/DeepPatel-2006/rosetta/actions/workflows/ci.yml/badge.svg)](https://github.com/DeepPatel-2006/rosetta/actions/workflows/ci.yml)
[![python](https://img.shields.io/badge/python-3.11%2B-blue.svg)](https://www.python.org/)
[![license](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

Rosetta is a standardization layer between an AI agent and arbitrary websites.
An agent never needs to know how any specific site works: it speaks a small,
fixed vocabulary of **canonical actions** (`search`, `lookup_item`,
`list_items`, `get_details`, `add_to_cart`, `submit_form`), and Rosetta
translates each one into the site-specific steps required to perform it.

> **New to the code?** Read [ARCHITECTURE.md](ARCHITECTURE.md) first — it maps
> out the project, tells you which files to read in which order, and walks
> through how one request flows from start to finish.

> **The one rule that matters:** action *names and I/O contracts* are
> standardized across all sites; the *workflow* to perform each action is
> site-specific. `lookup_item` on Site A and `lookup_item` on Site B accept the
> same input and return the same shape, even though the clicks, URLs, and
> selectors used to fulfill them are completely different. This is enforced
> **structurally** (schema validation at the boundary), not by convention.

## Architecture

```
agent ──speaks canonical vocab──▶  MCP server / CLI  (interface/)
                                         │
                    ┌────────────────────┼─────────────────────┐
                    ▼                     ▼                      ▼
              Registry            Executor / Runtime         Profiler
        (registry/*.yaml)        (executor/)                (profiler/)
        the controlled           validate input →           crawl → LLM map →
        vocabulary: names        run site Workflow →        validate workflows →
        + Pydantic I/O           normalize/validate         write profiles/<site>.yaml
        contracts                output                     (only place an LLM is used)
                                         │
                                         ▼
                                 Site Profiles
                              (profiles/<site>.yaml)
                          per-site Workflows = ordered Steps
```

First-class entities (all in [src/rosetta/models.py](src/rosetta/models.py) and the loaders):

| Concept | Where | What it is |
|---|---|---|
| **Canonical Action** | `registry/canonical_actions.yaml` → compiled to Pydantic | A standardized verb with a fixed name + input/output schema. |
| **Action Registry** | [src/rosetta/registry.py](src/rosetta/registry.py) | The authoritative, editable list of canonical actions. The only way to mint a new action is to add it here. |
| **Site Profile (Adapter)** | `profiles/<site>.yaml` | Which canonical actions a site supports, and the Workflow for each. |
| **Workflow / Step** | [src/rosetta/models.py](src/rosetta/models.py) | The site-specific recipe for one action: an ordered list of typed Steps (`navigate`, `fill`, `click`, `wait_for`, `extract`, `paginate`, `transform`). |
| **Executor / Runtime** | [src/rosetta/executor/](src/rosetta/executor/) | `execute(site, action, params)`: validate input → run Workflow via browser → normalize output → validate. **No LLM dependency.** |
| **Profiler** | [src/rosetta/profiler/](src/rosetta/profiler/) | `discover(url)`: crawl → map capabilities onto canonical actions (LLM) → validate proposed Workflows by dry-running them → emit a profile. |
| **Agent Interface** | [src/rosetta/interface/](src/rosetta/interface/) | MCP server (`discover`, `list_capabilities`, `execute`, `list_actions`) + a CLI mirror. |

### How the standardization rule is enforced

1. **Registry is the source of truth.** Profiles reference actions *by name*;
   `Executor._validate_profile` rejects any profile that names an action not in
   the registry. Workflows cannot invent actions.
2. **Input validated before running, output normalized after.** The Executor
   compiles each registry entry into a Pydantic input model and output model
   ([`schema_to_model`](src/rosetta/models.py)) and validates at both ends. Two
   sites therefore return byte-compatible shapes for the same action.
3. **The Profiler reuses, it doesn't duplicate.** The LLM mapper is instructed
   to map onto existing actions; a dependency-free
   [semantic matcher](src/rosetta/profiler/semantic.py) is the backstop that
   remaps near-duplicate proposals (e.g. `find_products` → `search`).
4. **New actions are proposed, not minted.** A genuinely novel capability is
   flagged `is_new` and written to `registry/proposed_actions.yaml` for human
   review — never silently added to the canonical registry.
5. **A test proves it.**
   [tests/test_standardization.py](tests/test_standardization.py)
   `test_cross_site_uniformity` profiles two structurally different sites, calls
   the same canonical action on each, and asserts both outputs validate against
   the same schema.

## Install

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m playwright install chromium   # for live runs
```

`ANTHROPIC_API_KEY` is required only for the Profiler's `discover` (the LLM
mapping step). The Executor, CLI `execute`, and the whole test suite need no
key and no LLM.

## Quick start (CLI)

```powershell
rosetta actions                       # the canonical vocabulary
rosetta sites                         # known site profiles
rosetta capabilities books_toscrape   # actions this site supports
rosetta execute books_toscrape search --params '{\"query\": \"light\", \"limit\": 5}'
rosetta discover https://quotes.toscrape.com   # profile a new site (browser + LLM)
```

## Acceptance demo (the headline)

`python examples/cross_site_demo.py` runs `search` against **books.toscrape.com**
and **quotes.toscrape.com** through the Executor and validates both results
against the single canonical `search` schema — despite each site using a
different DOM and a different Workflow. The same uniformity is proven offline
(no browser, no network) in `test_cross_site_uniformity`.

## Point an agent at the MCP server

```powershell
python -m rosetta.interface.mcp_server
```

It exposes four tools: `list_actions`, `list_capabilities(site)`,
`execute(site, action, params)`, and `discover(url)`. Register it with any MCP
client (e.g. Claude) the same way as any other stdio MCP server, pointing the
command at `python -m rosetta.interface.mcp_server` in this project's venv.

## Adding a new site (by hand)

Create `profiles/<site>.yaml`. List only canonical action names; for each, give
a `workflow` of steps. The selector grammar in `extract.fields` is:
`"css"` (text of first match), `"css@attr"` (an attribute), or `"@attr"`
(attribute of the matched element itself). The final `transform` reshapes the
raw extraction into the canonical output: `"$.items"` for a list extraction,
`"$.<field>"` for single-extraction fields, `"{{param}}"` for action inputs, and
`{}` / `[]` for literals. See
[profiles/books_toscrape.yaml](profiles/books_toscrape.yaml) for a worked
example. Profiles are plain, diff-friendly YAML — fixing a broken selector is a
one-line edit.

## Adding a new site (automatically)

`rosetta discover <url>` (or the MCP `discover` tool) crawls the page, reasons
over its accessibility tree + structure with the LLM mapper, proposes Workflows,
**dry-runs each one and keeps only those that produce schema-valid output**, and
writes `profiles/<slug>.yaml`. Any proposed *new* canonical action is routed to
`registry/proposed_actions.yaml` for review rather than used.

## Adding a new canonical action

Add an entry to [registry/canonical_actions.yaml](registry/canonical_actions.yaml)
with an `input` and `output` spec (field types; trailing `?` marks optional).
That is the *only* way to extend the vocabulary, which is what keeps action
meanings consistent everywhere. Restart/reload and every site may now reference
it.

## Tech stack & decisions

- **Python 3.11+, Pydantic v2** for every schema and for validation at the
  boundary. The registry's compact YAML type-spec is compiled into Pydantic
  models at load time (`schema_to_model`).
- **Playwright** for browser automation; the Profiler reasons over the
  **accessibility tree** for page structure (plus a small in-page heuristic that
  surfaces candidate CSS selectors for the mapper to build workflows from).
- **Anthropic SDK** (`claude-opus-4-8`) for the one LLM step, isolated behind
  [`profiler/mapper.py`](src/rosetta/profiler/mapper.py) and fully mockable
  (`MockMapper`). The Executor imports none of it.
- **MCP** as the primary agent interface, with a CLI mirror for local testing.
- **The Executor talks to a `PageDriver` protocol**, not to Playwright directly.
  The real driver is Playwright; the test suite uses a static-HTML driver
  (BeautifulSoup) so the full pipeline — templating, extraction grammar,
  transform, schema validation — runs offline.

## Tests

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

Phase-by-phase, all offline: registry (Phase 0), executor end-to-end (Phase 1),
profiler crawl→map→validate (Phase 2), interface facade + CLI (Phase 3),
standardization + cross-site uniformity + semantic matching (Phase 4).

## Constraints / non-goals

Not a general autonomous agent, CAPTCHA solver, or anti-bot bypass — the calling
agent does the reasoning; Rosetta provides standardized, reliable web actions.
Develop against the public sandbox sites (books/quotes.toscrape.com,
saucedemo.com, the-internet.herokuapp.com); respect robots.txt and rate-limit.
The Executor stays LLM-free; only the Profiler uses the LLM, and it is mockable.
