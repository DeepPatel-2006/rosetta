"""Phase 0 - the registry loads, validates, and compiles I/O models."""
import pytest
from pydantic import ValidationError

from rosetta.registry import load_registry

SEED = {"search", "lookup_item", "list_items", "get_details", "add_to_cart", "submit_form"}


def test_registry_loads_seed_actions():
    reg = load_registry()
    assert SEED.issubset(set(reg.names()))
    for name in SEED:
        assert name in reg


def test_input_validation_roundtrip():
    reg = load_registry()
    search = reg["search"]
    ok = search.validate_input({"query": "dune", "limit": 5})
    assert ok == {"query": "dune", "limit": 5}

    # optional field omitted is fine
    assert search.validate_input({"query": "dune"}) == {"query": "dune"}

    # missing required field rejected
    with pytest.raises(ValidationError):
        search.validate_input({"limit": 5})

    # extra unknown field rejected (strict contract)
    with pytest.raises(ValidationError):
        search.validate_input({"query": "x", "bogus": 1})


def test_output_validation_nested_shapes():
    reg = load_registry()
    out = reg["search"].validate_output(
        {"results": [{"id": "1", "title": "t", "url": "u", "snippet": "s"}]}
    )
    assert out["results"][0]["title"] == "t"

    item = reg["lookup_item"].validate_output(
        {"item": {"id": "1", "title": "t", "url": "u", "attributes": {"a": "b"}}}
    )
    assert item["item"]["attributes"] == {"a": "b"}

    with pytest.raises(ValidationError):
        reg["lookup_item"].validate_output({"item": {"id": "1"}})  # missing fields


def test_unknown_action_raises():
    reg = load_registry()
    with pytest.raises(KeyError):
        reg["definitely_not_an_action"]
