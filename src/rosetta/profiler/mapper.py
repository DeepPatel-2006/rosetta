"""Uses an AI model to guess how a web page maps onto our standard actions.

This is the ONLY file in Rosetta that talks to an AI model. It is kept separate
so the Executor never depends on it, and so the tests can use MockMapper (which
needs no network and no API key).

The model is told the list of allowed actions and one page's structure, and asks
it to describe a workflow for each action it thinks the page supports.
"""
from __future__ import annotations

import json
import os

from pydantic import BaseModel, Field

MODEL = "claude-opus-4-8"


class ActionProposal(BaseModel):
    action_name: str
    is_new: bool = False
    new_action_spec: dict | None = None   # filled in only when is_new is True
    workflow: list = Field(default_factory=list)
    confidence: float = 0.5
    reason: str = ""


class Mapper:
    """Base class. A real mapper must provide propose()."""

    def propose(self, observation, registry_vocab):
        raise NotImplementedError


SYSTEM_PROMPT = """You are Rosetta's site profiler. You are given:
  1. A controlled vocabulary of CANONICAL ACTIONS (fixed names + I/O contracts).
  2. An observation of one web page (accessibility outline, repeating element
     groups with candidate CSS selectors, forms, and nav links).

Your job: map the page's capabilities onto the EXISTING canonical actions and
propose a declarative Workflow for each one you can support.

Rules:
- Prefer reusing an existing canonical action by meaning. Only set is_new=true
  and fill new_action_spec when NOTHING in the vocabulary fits.
- A Workflow is an ordered list of steps. Allowed step shapes (use these keys):
    {"navigate": "<url, may use {{base_url}} or {{param}}>"}
    {"fill": {"selector": "<css>", "value": "{{param}}"}}
    {"click": {"selector": "<css>"}}
    {"wait_for": {"selector": "<css>"}}
    {"extract": {"selector": "<container css>", "mode": "list"|"single",
                 "fields": {"<out_field>": "<css>" | "<css>@attr" | "@attr"}}}
    {"transform": { ...map raw extraction to the canonical OUTPUT shape... }}
  In transform, use "$.items" for a list extraction, "$.<field>" for single
  extraction fields, "{{param}}" for action inputs, {} / [] for literals.
- The final transform MUST produce exactly the canonical action's output shape.
- Only emit actions you can actually fulfill from the observed selectors.

Respond by calling the structured output schema."""

# The shape we ask the model to return.
RESPONSE_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "proposals": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "action_name": {"type": "string"},
                    "is_new": {"type": "boolean"},
                    "new_action_spec": {"type": ["object", "null"]},
                    "workflow": {"type": "array", "items": {"type": "object"}},
                    "confidence": {"type": "number"},
                    "reason": {"type": "string"},
                },
                "required": ["action_name", "is_new", "workflow", "confidence", "reason"],
            },
        }
    },
    "required": ["proposals"],
}


class LLMMapper(Mapper):
    def __init__(self, client=None, model=MODEL):
        self._client = client
        self._model = model

    def _get_client(self):
        if self._client is None:
            import anthropic
            if not os.environ.get("ANTHROPIC_API_KEY"):
                raise RuntimeError(
                    "ANTHROPIC_API_KEY is not set; cannot run the LLM mapper. "
                    "Use MockMapper for offline runs."
                )
            self._client = anthropic.Anthropic()
        return self._client

    def propose(self, observation, registry_vocab):
        client = self._get_client()

        user_message = json.dumps(
            {"canonical_actions": registry_vocab, "page": observation}, indent=2
        )
        response = client.messages.create(
            model=self._model,
            max_tokens=8000,
            system=SYSTEM_PROMPT,
            output_config={"format": {"type": "json_schema", "schema": RESPONSE_SCHEMA}},
            messages=[{"role": "user", "content": user_message}],
        )

        # Find the text block in the response.
        text = ""
        for block in response.content:
            if block.type == "text":
                text = block.text
                break

        payload = json.loads(text)
        proposals = []
        for item in payload.get("proposals", []):
            proposals.append(ActionProposal.model_validate(item))
        return proposals


class MockMapper(Mapper):
    """A fake mapper for tests. Give it a list of proposals to return for any
    page, or a dict of {url_substring: proposals}."""

    def __init__(self, proposals):
        self._proposals = proposals

    def propose(self, observation, registry_vocab):
        if isinstance(self._proposals, list):
            return list(self._proposals)

        url = observation.get("url", "")
        for key in self._proposals:
            if key in url:
                return list(self._proposals[key])
        return []
