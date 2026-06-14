"""Loads the registry file: the master list of allowed actions.

The registry (registry/canonical_actions.yaml) is the single source of truth for
action names and what their inputs and outputs look like. Site profiles are only
allowed to use action names that appear here. Nothing else can invent an action.
"""
from __future__ import annotations

from pathlib import Path

import yaml

from .models import CanonicalAction

# Find registry/canonical_actions.yaml relative to this file.
DEFAULT_REGISTRY = Path(__file__).resolve().parents[2] / "registry" / "canonical_actions.yaml"


class Registry:
    """A simple container of CanonicalAction objects, keyed by name."""

    def __init__(self, actions, version=1):
        self._actions = actions      # dict: name -> CanonicalAction
        self.version = version

    def __contains__(self, name):
        return name in self._actions

    def __getitem__(self, name):
        if name not in self._actions:
            known = sorted(self._actions.keys())
            raise KeyError("Unknown canonical action " + repr(name) + ". Known: " + str(known))
        return self._actions[name]

    def get(self, name):
        return self._actions.get(name)

    def names(self):
        return sorted(self._actions.keys())

    def __iter__(self):
        return iter(self._actions.values())

    def __len__(self):
        return len(self._actions)


def load_registry(path=None):
    """Read the YAML file and build a Registry."""
    if path is None:
        path = DEFAULT_REGISTRY
    path = Path(path)

    if not path.exists():
        raise FileNotFoundError("Registry not found: " + str(path))

    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    raw_actions = data.get("actions") or {}
    if not raw_actions:
        raise ValueError("Registry " + str(path) + " defines no actions")

    actions = {}
    for name in raw_actions:
        if name in actions:
            raise ValueError("Duplicate canonical action " + repr(name))
        actions[name] = CanonicalAction.from_spec(name, raw_actions[name])

    version = int(data.get("version", 1))
    return Registry(actions, version=version)
