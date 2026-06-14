"""The data types used all over Rosetta.

There are two groups here:

1. The "config" types (Step, Workflow, SiteProfile, ExecResult). These describe
   what a site profile looks like. They are normal Pydantic models.

2. The types built from the registry file at run time (schema_to_model and
   CanonicalAction). These turn the small YAML description of an action's inputs
   and outputs into real Pydantic models so we can validate data.

We use Pydantic (a popular validation library) so that bad data is caught early
with a clear error instead of causing a confusing crash later.
"""
from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional, Type, Union

from pydantic import BaseModel, ConfigDict, Field, create_model


# ===== Step types =====
# A workflow is just an ordered list of steps. Each step is one small action
# like "go to this page" or "click this button". Every step has a "kind" so we
# know which one it is.


class Step(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: str


class NavigateStep(Step):
    kind: Literal["navigate"] = "navigate"
    url: str  # may contain {{template}} tokens, e.g. "{{base_url}}/search"


class FillStep(Step):
    kind: Literal["fill"] = "fill"
    selector: str
    value: str


class ClickStep(Step):
    kind: Literal["click"] = "click"
    selector: str


class PressStep(Step):
    # Press a key while a field is focused, e.g. Enter to submit a search box.
    kind: Literal["press"] = "press"
    selector: str
    key: str = "Enter"


class WaitForStep(Step):
    kind: Literal["wait_for"] = "wait_for"
    selector: Optional[str] = None
    state: Optional[Literal["load", "domcontentloaded", "networkidle"]] = None


class ExtractStep(Step):
    # Pull data out of the page. "fields" maps an output name to a small selector
    # string like "h3 a@href" (the text or an attribute of a matched element).
    kind: Literal["extract"] = "extract"
    selector: str
    mode: Literal["single", "list"] = "single"
    fields: Dict[str, str]
    limit: Optional[Any] = None  # cap the number of rows for a list


class PaginateStep(Step):
    kind: Literal["paginate"] = "paginate"
    next_selector: str
    max_pages: int = 1
    repeat_extract: int  # index of the extract step to repeat on each page


class TransformStep(Step):
    # Reshape the extracted data into the canonical output shape.
    kind: Literal["transform"] = "transform"
    mapping: Dict[str, Any]


class ApiCallStep(Step):
    # Get the data from a JSON API instead of a web page. Used for sites that
    # offer an official API (and for sites that block scrapers).
    kind: Literal["api_call"] = "api_call"
    url: str
    method: Literal["GET", "POST"] = "GET"
    query: Dict[str, Any] = Field(default_factory=dict)
    headers: Dict[str, str] = Field(default_factory=dict)
    body: Optional[Dict[str, Any]] = None
    result_path: Optional[str] = None  # dot path to the list/object in the JSON
    mode: Literal["single", "list"] = "single"
    fields: Dict[str, str] = Field(default_factory=dict)
    limit: Optional[Any] = None


# AnyStep lets Pydantic figure out which step class a piece of YAML is.
AnyStep = Union[
    NavigateStep,
    FillStep,
    ClickStep,
    PressStep,
    WaitForStep,
    ExtractStep,
    PaginateStep,
    TransformStep,
    ApiCallStep,
]

# Look up a step class by its "kind" name.
STEP_CLASSES = {
    "navigate": NavigateStep,
    "fill": FillStep,
    "click": ClickStep,
    "press": PressStep,
    "wait_for": WaitForStep,
    "extract": ExtractStep,
    "paginate": PaginateStep,
    "transform": TransformStep,
    "api_call": ApiCallStep,
}

# These steps need a real web browser. A workflow with none of them (only
# api_call/transform) can run without opening a browser at all.
BROWSER_STEP_KINDS = {
    "navigate", "fill", "click", "press", "wait_for", "extract", "paginate",
}

# For the short "one word" form of a step, which field the bare value goes into.
POSITIONAL_FIELD = {
    "navigate": "url",
    "click": "selector",
    "press": "selector",
    "wait_for": "selector",
}


def parse_step(raw: Dict[str, Any]) -> AnyStep:
    """Turn one raw dict from a profile YAML into a Step object.

    We accept two shapes:
      - the long form:  {"kind": "navigate", "url": "..."}
      - the short form: {"navigate": "..."}  or  {"extract": {...}}
    """
    # Long form: it already has a "kind" key.
    if "kind" in raw:
        kind = raw["kind"]
        step_class = STEP_CLASSES.get(kind)
        if step_class is None:
            raise ValueError("Unknown step kind: " + repr(kind))
        return step_class.model_validate(raw)

    # Short form: exactly one key, and that key is the step kind.
    if len(raw) != 1:
        raise ValueError("A short step must have exactly one key, got: " + str(list(raw)))

    kind = list(raw.keys())[0]
    body = raw[kind]
    step_class = STEP_CLASSES.get(kind)
    if step_class is None:
        raise ValueError("Unknown step kind: " + repr(kind))

    # {"navigate": "http://..."} - the value goes into one known field.
    if isinstance(body, str):
        field_name = POSITIONAL_FIELD.get(kind)
        if field_name is None:
            raise ValueError("Step " + repr(kind) + " cannot be written as a bare string")
        return step_class.model_validate({field_name: body})

    # {"extract": {...}} - the value is the step's fields.
    if isinstance(body, dict):
        # For transform, the dict IS the mapping, so wrap it.
        if kind == "transform":
            return step_class.model_validate({"mapping": body})
        return step_class.model_validate(body)

    raise ValueError("Invalid body for step " + repr(kind) + ": " + repr(body))


# ===== Workflow and Site Profile =====


class Workflow(BaseModel):
    model_config = ConfigDict(extra="forbid")
    steps: List[AnyStep]

    @classmethod
    def from_raw(cls, raw_steps: List[Dict[str, Any]]) -> "Workflow":
        steps = []
        for raw in raw_steps:
            steps.append(parse_step(raw))
        return cls(steps=steps)

    @property
    def needs_browser(self) -> bool:
        for step in self.steps:
            if step.kind in BROWSER_STEP_KINDS:
                return True
        return False


class SiteProfile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    site: str
    base_url: str
    actions: Dict[str, Workflow]              # action name -> its workflow
    notes: Dict[str, str] = Field(default_factory=dict)

    @classmethod
    def from_raw(cls, data: Dict[str, Any]) -> "SiteProfile":
        actions = {}
        raw_actions = data.get("actions") or {}
        for name in raw_actions:
            actions[name] = Workflow.from_raw(raw_actions[name]["workflow"])
        return cls(
            site=data["site"],
            base_url=data["base_url"],
            actions=actions,
            notes=data.get("notes") or {},
        )


class ExecResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    site: str
    action: str
    ok: bool
    data: Optional[Dict[str, Any]] = None   # the validated canonical output
    error: Optional[str] = None
    raw: Optional[Dict[str, Any]] = None    # debug: data before normalization


# ===== Building validators from the registry description =====
#
# WHAT THIS SECTION DOES (read this first):
# The registry file (registry/canonical_actions.yaml) describes each action's
# inputs and outputs in a tiny format, for example:
#
#     input:
#       query: {type: str}
#       limit?: {type: int}        # the "?" at the end means "optional"
#
# We want to turn that description into something that can CHECK real data, so
# that {"query": "dune"} is accepted but {"limit": 5} (missing query) is
# rejected with a clear error.
#
# Instead of writing a class by hand for every action, we build one
# automatically at run time. Pydantic has a helper called create_model() that
# builds a validator class from a plain dictionary of fields. That is the only
# "clever" part of this file; everything below is just preparing that
# dictionary. If you have not seen Pydantic before, all you need to know is:
# "a Pydantic model checks that a dict has the right fields and types."

# The simple types the registry can name, mapped to real Python types.
SCALAR_TYPES = {
    "str": str,
    "int": int,
    "float": float,
    "bool": bool,
    "dict": Dict[str, Any],
}


def python_type_for(spec, name_hint):
    """Given one field description like {"type": "str"}, return its Python type.

    A description can be:
      - a simple type:  {"type": "str"}          -> str
      - a nested object:{"type": "obj", "fields": {...}}
      - a list:         {"type": "list", "item": {...}}
    Objects and lists can contain more fields, so this function calls itself
    (recursion) to handle whatever is inside them.
    """
    if not isinstance(spec, dict):
        raise ValueError("Field spec for " + repr(name_hint) + " must be a mapping")

    type_name = spec.get("type")

    # Simplest case: a plain type like str or int.
    if type_name in SCALAR_TYPES:
        return SCALAR_TYPES[type_name]

    # A nested object: build a small validator for the fields inside it.
    if type_name == "obj":
        return schema_to_model(name_hint + "_Obj", spec["fields"])

    # A list: work out the type of one item, then say "a list of that".
    if type_name == "list":
        item = spec["item"]
        if isinstance(item, dict) and "type" in item:
            item_type = python_type_for(item, name_hint + "_Item")
        else:
            # the item is itself a group of fields, so build a validator for it
            item_type = schema_to_model(name_hint + "_Item", item)
        return List[item_type]

    raise ValueError("Unknown type " + repr(type_name) + " for field " + repr(name_hint))


def schema_to_model(name, fields_spec):
    """Build a Pydantic validator class from a registry field description.

    A field name ending in "?" is optional.

    We fill a dictionary that create_model() understands. For each field it wants
    a pair: (the field's type, its default value). A default of "..." (Python's
    Ellipsis) is Pydantic's way of saying "this field is required".
    """
    model_fields = {}
    for raw_name in fields_spec:
        spec = fields_spec[raw_name]

        # A trailing "?" marks the field optional; strip it off the real name.
        optional = raw_name.endswith("?")
        if optional:
            clean_name = raw_name[:-1]
        else:
            clean_name = raw_name

        field_type = python_type_for(spec, name + "_" + clean_name)

        if optional:
            # Optional[...] allows None; the default None means "may be left out".
            model_fields[clean_name] = (Optional[field_type], None)
        else:
            # "..." means the field is required.
            model_fields[clean_name] = (field_type, ...)

    # extra="forbid" makes the validator reject any unexpected extra fields.
    return create_model(name, __config__=ConfigDict(extra="forbid"), **model_fields)


class CanonicalAction(BaseModel):
    """One standardized action, with a model for its input and one for its output."""

    model_config = ConfigDict(arbitrary_types_allowed=True)
    name: str
    description: str = ""
    input_model: Type[BaseModel]
    output_model: Type[BaseModel]

    def validate_input(self, params: Dict[str, Any]) -> Dict[str, Any]:
        clean = self.input_model.model_validate(params)
        return clean.model_dump(exclude_none=True)

    def validate_output(self, data: Dict[str, Any]) -> Dict[str, Any]:
        clean = self.output_model.model_validate(data)
        return clean.model_dump(exclude_none=True)

    @classmethod
    def from_spec(cls, name: str, spec: Dict[str, Any]) -> "CanonicalAction":
        # Turn "lookup_item" into "LookupItem" for the model class names.
        title = ""
        for part in name.split("_"):
            title += part.capitalize()
        return cls(
            name=name,
            description=spec.get("description", ""),
            input_model=schema_to_model(title + "Input", spec.get("input", {})),
            output_model=schema_to_model(title + "Output", spec.get("output", {})),
        )
