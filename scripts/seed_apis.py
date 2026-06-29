"""Batch-seed API profiles from a compact spec table, then verify each one with
a live call. Only profiles whose canonical action actually returns schema-valid
data are kept; the rest are deleted and reported. This is the scalable way to
grow the catalog: generate -> validate -> keep passers.

Run:  python scripts/seed_apis.py
"""
import sys
import time
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from rosetta.executor.runtime import Executor   # noqa: E402
from rosetta.registry import load_registry      # noqa: E402

PROFILES = ROOT / "profiles"

# Each spec = one site + one canonical action (search/list_items/lookup_item),
# served by a no-key public JSON API. (name, base_url, action, url, query,
# result_path, fields, test_params)
SPECS = [
    dict(name="deezer", base_url="https://www.deezer.com", action="search",
         url="https://api.deezer.com/search", query={"q": "{{query}}"},
         result_path="data",
         fields={"id": "id", "title": "title", "url": "link", "snippet": "artist.name"},
         test={"query": "daft punk", "limit": 3}),
    dict(name="themealdb", base_url="https://www.themealdb.com", action="search",
         url="https://www.themealdb.com/api/json/v1/1/search.php", query={"s": "{{query}}"},
         result_path="meals",
         fields={"id": "idMeal", "title": "strMeal", "url": "strMealThumb"},
         test={"query": "chicken", "limit": 3}),
    dict(name="cocktaildb", base_url="https://www.thecocktaildb.com", action="search",
         url="https://www.thecocktaildb.com/api/json/v1/1/search.php", query={"s": "{{query}}"},
         result_path="drinks",
         fields={"id": "idDrink", "title": "strDrink", "url": "strDrinkThumb"},
         test={"query": "margarita", "limit": 3}),
    dict(name="crossref", base_url="https://www.crossref.org", action="search",
         url="https://api.crossref.org/works",
         query={"query": "{{query}}", "rows": "{{limit}}"},
         result_path="message.items",
         fields={"id": "DOI", "title": "title.0", "url": "URL"},
         test={"query": "deep learning", "limit": 3}),
    dict(name="wikidata", base_url="https://www.wikidata.org", action="search",
         url="https://www.wikidata.org/w/api.php",
         query={"action": "wbsearchentities", "search": "{{query}}",
                "language": "en", "format": "json"},
         result_path="search",
         fields={"id": "id", "title": "label", "url": "concepturi", "snippet": "description"},
         test={"query": "einstein", "limit": 3}),
    dict(name="rickandmorty", base_url="https://rickandmortyapi.com", action="search",
         url="https://rickandmortyapi.com/api/character/", query={"name": "{{query}}"},
         result_path="results",
         fields={"id": "id", "title": "name", "url": "url", "snippet": "species"},
         test={"query": "rick", "limit": 3}),
    dict(name="thesportsdb", base_url="https://www.thesportsdb.com", action="search",
         url="https://www.thesportsdb.com/api/v1/json/3/searchteams.php",
         query={"t": "{{query}}"}, result_path="teams",
         fields={"id": "idTeam", "title": "strTeam", "url": "strTeamBadge",
                 "snippet": "strLeague"},
         test={"query": "arsenal", "limit": 3}),
    dict(name="universities", base_url="http://universities.hipolabs.com", action="search",
         url="http://universities.hipolabs.com/search", query={"name": "{{query}}"},
         result_path=None,
         fields={"id": "name", "title": "name", "url": "web_pages.0"},
         test={"query": "oxford", "limit": 3}),
    dict(name="openfoodfacts", base_url="https://world.openfoodfacts.org", action="search",
         url="https://world.openfoodfacts.org/cgi/search.pl",
         query={"search_terms": "{{query}}", "json": "1", "page_size": "{{limit}}"},
         result_path="products",
         fields={"id": "code", "title": "product_name", "url": "url"},
         test={"query": "nutella", "limit": 3}),
    dict(name="ghibli", base_url="https://ghibliapi.vercel.app", action="list_items",
         url="https://ghibliapi.vercel.app/films", query={}, result_path=None,
         fields={"id": "id", "title": "title", "url": "url"},
         test={}),
    dict(name="datamuse", base_url="https://www.datamuse.com", action="search",
         url="https://api.datamuse.com/words", query={"ml": "{{query}}", "max": "{{limit}}"},
         result_path=None,
         fields={"id": "word", "title": "word", "url": "word"},
         test={"query": "ocean", "limit": 5}),
    dict(name="dragonball", base_url="https://dragonball-api.com", action="search",
         url="https://dragonball-api.com/api/characters", query={"name": "{{query}}"},
         result_path=None,
         fields={"id": "id", "title": "name", "url": "image"},
         test={"query": "goku", "limit": 3}),
    dict(name="cheapshark", base_url="https://www.cheapshark.com", action="search",
         url="https://www.cheapshark.com/api/1.0/games",
         query={"title": "{{query}}", "limit": "{{limit}}"}, result_path=None,
         fields={"id": "gameID", "title": "external", "url": "thumb"},
         test={"query": "witcher", "limit": 3}),
    dict(name="freetogame", base_url="https://www.freetogame.com", action="list_items",
         url="https://www.freetogame.com/api/games", query={}, result_path=None,
         fields={"id": "id", "title": "title", "url": "game_url"},
         test={}),
    dict(name="kitsu", base_url="https://kitsu.io", action="search",
         url="https://kitsu.io/api/edge/anime",
         query={"filter[text]": "{{query}}", "page[limit]": "{{limit}}"},
         result_path="data",
         fields={"id": "id", "title": "attributes.canonicalTitle",
                 "url": "attributes.slug|prepend:https://kitsu.io/anime/"},
         test={"query": "naruto", "limit": 3}),
    dict(name="chucknorris", base_url="https://api.chucknorris.io", action="search",
         url="https://api.chucknorris.io/jokes/search", query={"query": "{{query}}"},
         result_path="result",
         fields={"id": "id", "title": "value|collapse", "url": "url"},
         test={"query": "computer", "limit": 3}),
    dict(name="semanticscholar", base_url="https://www.semanticscholar.org", action="search",
         url="https://api.semanticscholar.org/graph/v1/paper/search",
         query={"query": "{{query}}", "limit": "{{limit}}", "fields": "title,url"},
         result_path="data",
         fields={"id": "paperId", "title": "title", "url": "url"},
         test={"query": "transformers", "limit": 3}),
    dict(name="openalex", base_url="https://openalex.org", action="search",
         url="https://api.openalex.org/works",
         query={"search": "{{query}}", "per-page": "{{limit}}"},
         result_path="results",
         fields={"id": "id", "title": "title", "url": "id"},
         test={"query": "graph neural networks", "limit": 3}),
]


def build_profile(spec: dict) -> dict:
    api = {"url": spec["url"], "mode": "list", "fields": spec["fields"]}
    if spec["query"]:
        api["query"] = spec["query"]
    if spec["result_path"] is not None:
        api["result_path"] = spec["result_path"]
    if spec["action"] in ("search", "list_items"):
        api["limit"] = "{{limit}}" if "limit" in spec.get("test", {}) else None
    out_key = "results" if spec["action"] == "search" else "items"
    return {
        "site": spec["name"],
        "base_url": spec["base_url"],
        "actions": {
            spec["action"]: {"workflow": [
                {"api_call": {k: v for k, v in api.items() if v is not None}},
                {"transform": {out_key: "$.items"}},
            ]}
        },
    }


def main():
    registry = load_registry()
    kept, failed = [], []
    for spec in SPECS:
        path = PROFILES / f"{spec['name']}.yaml"
        if path.exists():
            print(f"skip   {spec['name']:14} (already exists)")
            continue
        path.write_text(yaml.safe_dump(build_profile(spec), sort_keys=False), encoding="utf-8")
        ex = Executor(registry=registry)
        ok = False
        err = ""
        for attempt in range(2):
            res = ex.execute(spec["name"], spec["action"], spec["test"])
            if res.ok and (res.data.get("results") or res.data.get("items")):
                ok = True
                break
            err = res.error or "empty result"
            time.sleep(1.0)
        if ok:
            n = len(res.data.get("results") or res.data.get("items"))
            print(f"KEEP   {spec['name']:14} {spec['action']:11} -> {n} results")
            kept.append(spec["name"])
        else:
            path.unlink(missing_ok=True)
            print(f"DROP   {spec['name']:14} {spec['action']:11} -> {err[:60]}")
            failed.append(spec["name"])
    print(f"\nKept {len(kept)} / {len(SPECS)}: {', '.join(kept)}")
    if failed:
        print(f"Dropped: {', '.join(failed)}")


if __name__ == "__main__":
    main()
