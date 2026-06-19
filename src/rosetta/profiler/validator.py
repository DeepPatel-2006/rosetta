"""Checks proposed workflows by actually running them, and keeps the ones that
work.

We only trust a proposed workflow if, when run against the page, it produces
output that matches the action's rules. Anything that errors or comes out the
wrong shape is thrown away. Proposals for brand-new actions are not run; they
are set aside for a human to review.
"""
from __future__ import annotations

from ..executor.runtime import Executor
from ..models import SiteProfile, Workflow


def default_params_for(action, base_url):
    """Some example input to test each action with."""
    if action == "search":
        return {"query": "test"}
    if action == "list_items":
        return {}
    if action == "get_details":
        return {"url": base_url}
    if action == "lookup_item":
        return {"item_id": base_url}
    if action == "add_to_cart":
        return {"item_id": base_url}
    if action == "submit_form":
        return {"form": "default", "fields": {}}
    return {}


class ValidationResult:
    def __init__(self):
        self.kept = {}          # action name -> Workflow that worked
        self.rejected = []      # list of {"action": ..., "error": ...}
        self.review_queue = []  # proposals for new actions, for a human to review


def validate_proposals(site, base_url, proposals, registry, driver, samples=None):
    result = ValidationResult()
    if samples is None:
        samples = {}

    for proposal in proposals:
        # A proposal for a new action is never run automatically.
        if proposal.is_new or proposal.action_name not in registry:
            result.review_queue.append(proposal)
            continue

        if not proposal.workflow:
            result.rejected.append({"action": proposal.action_name, "error": "empty workflow"})
            continue

        # Build a Workflow object from the proposed steps.
        try:
            workflow = Workflow.from_raw(proposal.workflow)
        except Exception as error:
            result.rejected.append({"action": proposal.action_name, "error": "parse: " + str(error)})
            continue

        # Make a temporary one-action profile and run it through the Executor.
        trial_profile = SiteProfile(
            site=site, base_url=base_url,
            actions={proposal.action_name: workflow},
        )
        executor = Executor(registry=registry)
        executor.register_profile(trial_profile)

        if proposal.action_name in samples:
            params = samples[proposal.action_name]
        else:
            params = default_params_for(proposal.action_name, base_url)

        outcome = executor.execute(site, proposal.action_name, params, driver=driver)
        if outcome.ok:
            result.kept[proposal.action_name] = workflow
        else:
            result.rejected.append({"action": proposal.action_name, "error": outcome.error})

    return result
