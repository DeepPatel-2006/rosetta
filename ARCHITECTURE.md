# How Rosetta works (a guide for reading the code)

This is a map of the project for someone reading it for the first time. You do
not need to know every library. If you know basic Python (functions, loops,
classes, dictionaries), you can follow the important parts.

## The one big idea

An AI agent should be able to say "search this site" or "look up this item" the
same way on **every** website, without knowing how each site works. Rosetta
makes that possible:

- There is a fixed list of **actions** (`search`, `lookup_item`, `list_items`,
  `get_details`, `add_to_cart`, `submit_form`). Every site uses these same
  names, and every action always returns the same shape of data.
- Each site has a **profile**: a small recipe (list of steps) for doing each
  action on that particular site.
- The agent only speaks the fixed action names. Rosetta translates.

## Read the code in this order

Start simple, end with the trickiest file:

1. **`registry/canonical_actions.yaml`** - the master list of actions and what
   their inputs/outputs look like. Just data, no code.
2. **`profiles/books_toscrape.yaml`** - one site's recipe. See how `search` is a
   list of steps: go to a page, pull out the book titles, reshape the result.
   Compare it with `profiles/openlibrary.yaml`, which does the same `search`
   using an API instead of a web page.
3. **`src/rosetta/executor/steps.py`** - the code that runs one step at a time.
   Jump to `run_step()` near the bottom: it is one `if` branch per kind of step.
4. **`src/rosetta/executor/runtime.py`** - the `Executor`. `execute()` ties it
   together: check the input, run the steps, check the output.
5. **`src/rosetta/interface/cli.py`** and **`interface/service.py`** - how a
   person or an agent calls all of the above.
6. **`src/rosetta/profiler/`** - the part that writes a new site profile
   automatically using an AI model. Optional; only needed for `discover`.
7. **`src/rosetta/models.py`** and **`registry.py`** - save these for last. They
   use a validation library (Pydantic) to check data. The trickiest bit is
   `schema_to_model`, which builds a checker from the registry file; it has long
   comments explaining what it does.

## How one request flows (example: search on books_toscrape)

```
agent/CLI  ->  Executor.execute("books_toscrape", "search", {"query": "dune"})
                 |
                 1. check the input matches the "search" rules
                 2. load profiles/books_toscrape.yaml
                 3. run its "search" steps one by one (steps.py -> run_step):
                      - navigate to the catalog page
                      - extract each book's id/title/url
                      - transform the raw data into {"results": [...]}
                 4. check the output matches the "search" rules
                 5. return {"ok": true, "data": {"results": [...]}}
```

The same call with `"wikipedia"` or `"github"` instead of `"books_toscrape"`
returns the exact same shape, even though the steps inside are completely
different (one scrapes HTML, one calls an API). That sameness is the whole point.

## The folders

| Folder | What it holds |
|---|---|
| `registry/` | the master list of actions (the "vocabulary") |
| `profiles/` | one YAML recipe per website |
| `src/rosetta/executor/` | runs a site's steps and checks the results |
| `src/rosetta/profiler/` | writes a new site profile with AI help |
| `src/rosetta/interface/` | the CLI and the MCP server an agent talks to |
| `tests/` | small tests that run offline (no browser, no API key) |

## Where things are checked

Two checks make every site's output look the same:

- **Before running:** the input is checked against the action's rules.
- **After running:** the output is checked and cleaned into the standard shape.

Both live in `runtime.py` (`execute`) and use the validators built in
`models.py`. If a site's recipe produces the wrong shape, the request fails
loudly instead of returning bad data.
