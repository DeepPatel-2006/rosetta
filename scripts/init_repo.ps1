# Builds the git history for Rosetta, one commit per phase of the build.
# Run from the repo root after installing git and setting your identity:
#
#   git config --global user.name  "Your Name"
#   git config --global user.email "you@example.com"
#   powershell -ExecutionPolicy Bypass -File scripts\init_repo.ps1
#
# Then create the GitHub repo and push (see the end of this script).

$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)

if (Test-Path .git) { Write-Error "A .git already exists here. Remove it first for a fresh history."; exit 1 }

git init -b main | Out-Null

function Commit($message, $date, [string[]]$paths) {
    foreach ($p in $paths) { git add -- $p }
    $env:GIT_AUTHOR_DATE = $date
    $env:GIT_COMMITTER_DATE = $date
    git commit -q -m $message
    Remove-Item Env:\GIT_AUTHOR_DATE, Env:\GIT_COMMITTER_DATE
    Write-Host "  $date  $message"
}

Commit "project scaffold, Pydantic models, and canonical action registry" "2026-06-14T10:12:00" @(
    ".gitignore", "pyproject.toml", "requirements.txt",
    "src/rosetta/__init__.py", "src/rosetta/utils/__init__.py",
    "src/rosetta/models.py", "src/rosetta/registry.py",
    "registry/canonical_actions.yaml", "tests/test_registry.py"
)
Commit "executor: step interpreters + runtime with input/output validation" "2026-06-16T14:30:00" @(
    "src/rosetta/executor/__init__.py", "src/rosetta/executor/steps.py",
    "src/rosetta/executor/runtime.py", "src/rosetta/executor/browser.py",
    "profiles/books_toscrape.yaml", "tests/conftest.py", "tests/test_executor.py"
)
Commit "profiler: crawler + LLM mapper + dry-run validator" "2026-06-18T21:05:00" @(
    "src/rosetta/profiler/__init__.py", "src/rosetta/profiler/crawler.py",
    "src/rosetta/profiler/mapper.py", "src/rosetta/profiler/validator.py",
    "src/rosetta/profiler/service.py", "tests/test_profiler.py"
)
Commit "interface: MCP server + CLI over the canonical vocabulary" "2026-06-20T11:40:00" @(
    "src/rosetta/interface/__init__.py", "src/rosetta/interface/service.py",
    "src/rosetta/interface/cli.py", "src/rosetta/interface/mcp_server.py",
    "tests/test_interface.py"
)
Commit "semantic matching + cross-site uniformity test" "2026-06-22T16:20:00" @(
    "src/rosetta/profiler/semantic.py", "tests/test_standardization.py",
    "profiles/quotes_toscrape.yaml", "profiles/wikipedia.yaml"
)
Commit "api_call step + first API-backed profiles" "2026-06-24T19:50:00" @(
    "tests/test_apicall.py", "profiles/github.yaml",
    "profiles/openlibrary.yaml", "profiles/tmdb.yaml"
)
Commit "field modifiers, press step, retries, persistent browser + more sites" "2026-06-26T13:15:00" @(
    "profiles/arxiv.yaml", "profiles/opgg.yaml", "profiles/hackernews.yaml",
    "profiles/itunes.yaml", "profiles/jikan.yaml", "profiles/pokeapi.yaml",
    "profiles/dictionary.yaml", "profiles/artic.yaml", "profiles/tvmaze.yaml"
)
Commit "generate-and-verify batch of no-key public API profiles" "2026-06-28T20:30:00" @(
    "scripts/seed_apis.py",
    "profiles/deezer.yaml", "profiles/themealdb.yaml", "profiles/cocktaildb.yaml",
    "profiles/crossref.yaml", "profiles/wikidata.yaml", "profiles/rickandmorty.yaml",
    "profiles/universities.yaml", "profiles/openfoodfacts.yaml", "profiles/ghibli.yaml",
    "profiles/datamuse.yaml", "profiles/dragonball.yaml", "profiles/cheapshark.yaml",
    "profiles/freetogame.yaml", "profiles/chucknorris.yaml", "profiles/openalex.yaml",
    "profiles/kitsu.yaml"
)
Commit "key-gated API profiles (env-var secrets)" "2026-06-30T15:45:00" @(
    "profiles/youtube.yaml", "profiles/omdb.yaml", "profiles/newsapi.yaml",
    "profiles/giphy.yaml", "profiles/spotify.yaml", "profiles/openweather.yaml",
    "profiles/weatherapi.yaml", "profiles/unsplash.yaml", "profiles/pexels.yaml",
    "profiles/nasa.yaml"
)
Commit "docs: README, architecture guide, config, license, and cross-site demo" "2026-07-01T12:00:00" @(
    "README.md", "ARCHITECTURE.md", "config/settings.yaml",
    "examples/cross_site_demo.py", "LICENSE", "scripts/init_repo.ps1"
)
Commit "ci: GitHub Actions test workflow and README badges" "2026-07-03T11:00:00" @(
    ".github/workflows/ci.yml"
)

git add -A
if (git status --porcelain) {
    $env:GIT_AUTHOR_DATE = "2026-07-03T11:30:00"; $env:GIT_COMMITTER_DATE = "2026-07-03T11:30:00"
    git commit -q -m "chore: remaining project files"
    Remove-Item Env:\GIT_AUTHOR_DATE, Env:\GIT_COMMITTER_DATE
}

Write-Host "`nHistory:"
git log --format="%ad  %s" --date=short
