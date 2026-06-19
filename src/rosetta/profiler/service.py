"""Ties the profiler together: crawl -> map -> validate -> write a profile file.

Given a URL, this crawls the page, asks the AI mapper for candidate workflows,
runs them to see which ones work, and writes a profiles/<site>.yaml file with the
ones that passed. Proposed brand-new actions are written to a separate review
file, never added to the registry automatically.
"""
from __future__ import annotations

from pathlib import Path
from urllib.parse import urlparse

import yaml

from ..executor.runtime import DEFAULT_PROFILES_DIR
from ..models import SiteProfile
from ..registry import DEFAULT_REGISTRY, load_registry
from .crawler import crawl
from .semantic import match_action
from .validator import validate_proposals


class ProfileResult:
    def __init__(self, profile, validation, yaml_path=None, review_queue=None):
        self.profile = profile
        self.validation = validation
        self.yaml_path = yaml_path
        self.review_queue = review_queue or []

    def capabilities(self):
        return sorted(self.profile.actions.keys())


def registry_vocab(registry_path=None):
    """Read the registry file as a plain dict for the AI mapper to look at."""
    if registry_path is None:
        registry_path = DEFAULT_REGISTRY
    data = yaml.safe_load(Path(registry_path).read_text(encoding="utf-8")) or {}
    return data.get("actions", {})


def profile_site(url, mapper, registry=None, driver=None, observation=None,
                 base_url=None, site_name=None, samples=None, write=True,
                 profiles_dir=DEFAULT_PROFILES_DIR, registry_path=None):
    """Profile one site.

    For real use, pass just the url and a mapper: the page is crawled and a
    browser is used to check the workflows. For tests, pass a ready-made
    observation and a fake driver.
    """
    if registry is None:
        registry = load_registry(registry_path)
    if observation is None:
        observation = crawl(url)

    site = site_name or observation.site_slug()
    base = base_url or origin_of(url)

    vocab = registry_vocab(registry_path)
    proposals = mapper.propose(observation.to_prompt_dict(), vocab)
    proposals = reconcile_names(proposals, registry, vocab)

    # Check the proposals by running them (with a real or fake driver).
    if driver is None:
        from ..executor.browser import playwright_driver
        with playwright_driver(base) as opened:
            validation = validate_proposals(site, base, proposals, registry, opened, samples)
    else:
        validation = validate_proposals(site, base, proposals, registry, driver, samples)

    # Carry the mapper's reason across as a note for the actions we kept.
    notes = {}
    for proposal in proposals:
        if proposal.action_name in validation.kept and proposal.reason:
            notes[proposal.action_name] = proposal.reason

    profile = SiteProfile(site=site, base_url=base, actions=dict(validation.kept), notes=notes)

    yaml_path = None
    if write and profile.actions:
        yaml_path = Path(profiles_dir) / (site + ".yaml")
        yaml_path.write_text(profile_to_yaml(profile), encoding="utf-8")

    if write and validation.review_queue:
        append_review_queue(site, validation.review_queue, registry_path)

    return ProfileResult(
        profile=profile,
        validation=validation,
        yaml_path=yaml_path,
        review_queue=validation.review_queue,
    )


def profile_to_yaml(profile):
    """Turn a SiteProfile back into the editable YAML format."""
    doc = {"site": profile.site, "base_url": profile.base_url}
    if profile.notes:
        doc["notes"] = profile.notes

    actions = {}
    for name in profile.actions:
        actions[name] = {"workflow": workflow_to_raw(profile.actions[name])}
    doc["actions"] = actions

    return yaml.safe_dump(doc, sort_keys=False, allow_unicode=True)


def workflow_to_raw(workflow):
    """Turn a Workflow back into a list of short step dicts for YAML."""
    raw = []
    for step in workflow.steps:
        fields = step.model_dump(exclude_none=True)
        kind = fields.pop("kind")
        if kind == "transform":
            raw.append({"transform": fields["mapping"]})
        elif kind == "navigate":
            raw.append({"navigate": fields["url"]})
        elif kind == "click":
            raw.append({"click": {"selector": fields["selector"]}})
        elif kind == "wait_for":
            raw.append({"wait_for": fields})
        else:
            raw.append({kind: fields})
    return raw


def reconcile_names(proposals, registry, vocab):
    """If a 'new' action is really an existing one, rename it to the real one."""
    result = []
    for proposal in proposals:
        if proposal.is_new:
            spec = proposal.new_action_spec or {}
            description = proposal.reason or spec.get("description", "")
            matched, score = match_action(proposal.action_name, description, registry, vocab)
            if matched is not None:
                new_reason = (proposal.reason + " [remapped to canonical "
                              + repr(matched) + " (score " + format(score, ".2f") + ")]").strip()
                proposal = proposal.model_copy(update={
                    "action_name": matched,
                    "is_new": False,
                    "new_action_spec": None,
                    "reason": new_reason,
                })
        result.append(proposal)
    return result


def append_review_queue(site, review_queue, registry_path):
    """Save proposed new actions to a review file (never to the real registry)."""
    if registry_path:
        base_dir = Path(registry_path).parent
    else:
        base_dir = DEFAULT_REGISTRY.parent
    path = base_dir / "proposed_actions.yaml"

    existing = {}
    if path.exists():
        existing = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    proposals = existing.get("proposals", [])

    for proposal in review_queue:
        proposals.append({
            "from_site": site,
            "action_name": proposal.action_name,
            "spec": proposal.new_action_spec,
            "reason": proposal.reason,
        })

    path.write_text(
        yaml.safe_dump({"proposals": proposals}, sort_keys=False, allow_unicode=True),
        encoding="utf-8",
    )


def origin_of(url):
    """Return the "scheme://host" part of a URL."""
    parts = urlparse(url)
    if parts.scheme:
        return parts.scheme + "://" + parts.netloc
    return url
