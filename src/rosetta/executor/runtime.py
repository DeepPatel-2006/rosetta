"""The Executor: the part that actually runs an action on a site.

Given a site name, an action name, and some input, it:
  1. checks the input matches the action's rules,
  2. runs that site's list of steps (with a browser or an API call),
  3. reshapes the result into the standard output shape,
  4. checks the output matches the action's rules,
  5. returns an ExecResult.

Steps 1 and 4 are what make every site's output look the same. There is no AI
code in here on purpose.
"""
from __future__ import annotations

import os
from pathlib import Path

import yaml

from ..models import ExecResult, SiteProfile, TransformStep
from ..registry import load_registry
from .steps import run_step

# Find the profiles/ folder relative to this file.
DEFAULT_PROFILES_DIR = Path(__file__).resolve().parents[3] / "profiles"


class Executor:
    def __init__(self, registry=None, profiles_dir=DEFAULT_PROFILES_DIR, driver_factory=None):
        if registry is None:
            registry = load_registry()
        self.registry = registry
        self.profiles_dir = Path(profiles_dir)
        # A function that opens a browser when we need one. May be None for
        # API-only work or tests (which pass a driver directly).
        self._driver_factory = driver_factory
        self._profiles = {}   # cache: site name -> SiteProfile

    # ----- loading site profiles -----

    def load_profile(self, site):
        if site in self._profiles:
            return self._profiles[site]

        path = self.profiles_dir / (site + ".yaml")
        if not path.exists():
            raise FileNotFoundError("No profile for site " + repr(site) + ": " + str(path))

        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        profile = SiteProfile.from_raw(data)
        self._check_profile(profile)
        self._profiles[site] = profile
        return profile

    def register_profile(self, profile):
        """Add an already-built profile (used by tests and the profiler)."""
        self._check_profile(profile)
        self._profiles[profile.site] = profile

    def _check_profile(self, profile):
        # A profile may only use action names that exist in the registry.
        for action in profile.actions:
            if action not in self.registry:
                raise ValueError(
                    "Profile " + repr(profile.site) + " uses action " + repr(action)
                    + ", which is not in the registry."
                )

    def capabilities(self, site):
        profile = self.load_profile(site)
        return sorted(profile.actions.keys())

    # ----- running an action -----

    def execute(self, site, action, params, driver=None):
        # The action must be a known canonical action.
        if action not in self.registry:
            known = sorted(self.registry.names())
            return ExecResult(
                site=site, action=action, ok=False,
                error="Unknown canonical action " + repr(action) + ". Known: " + str(known),
            )
        canonical = self.registry[action]

        # The site must exist.
        try:
            profile = self.load_profile(site)
        except FileNotFoundError as error:
            return ExecResult(site=site, action=action, ok=False, error=str(error))

        # The site must support this action.
        if action not in profile.actions:
            return ExecResult(
                site=site, action=action, ok=False,
                error="Site " + repr(site) + " does not support action " + repr(action) + ".",
            )

        # Step 1: check the input.
        try:
            clean_params = canonical.validate_input(params)
        except Exception as error:
            return ExecResult(site=site, action=action, ok=False, error="input: " + str(error))

        # Set up the values that steps can use in {{...}} placeholders.
        ctx = {"base_url": profile.base_url, "env": dict(os.environ)}
        for key in clean_params:
            ctx[key] = clean_params[key]

        workflow = profile.actions[action]

        # If the workflow only calls an API, we don't need a browser at all.
        if not workflow.needs_browser:
            return self._run(site, action, canonical, workflow, ctx, None)

        # Otherwise we need a driver: either one passed in, or one we open.
        if driver is not None:
            return self._run(site, action, canonical, workflow, ctx, driver)

        if self._driver_factory is None:
            return ExecResult(
                site=site, action=action, ok=False,
                error="No driver supplied and no driver_factory configured.",
            )

        with self._driver_factory(profile.base_url) as opened_driver:
            return self._run(site, action, canonical, workflow, ctx, opened_driver)

    def _run(self, site, action, canonical, workflow, ctx, driver):
        scratch = {}   # raw data pulled from the page/API
        output = {}    # the reshaped, canonical output

        try:
            steps = workflow.steps
            for step in steps:
                run_step(driver, step, steps, ctx, scratch, output)

            # If there was no transform step, the scratch data is the output.
            has_transform = False
            for step in steps:
                if isinstance(step, TransformStep):
                    has_transform = True
                    break
            if not has_transform:
                output = dict(scratch)

            # Step 4: check and clean up the output.
            data = canonical.validate_output(output)
        except Exception as error:
            return ExecResult(site=site, action=action, ok=False, error=str(error), raw=scratch)

        return ExecResult(site=site, action=action, ok=True, data=data, raw=scratch)
