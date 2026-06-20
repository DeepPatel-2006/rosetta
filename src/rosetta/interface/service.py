"""A small helper class shared by the CLI and the MCP server.

It gives both front-ends the same four operations: list the actions, list a
site's capabilities, run an action, and discover a new site. Keeping this in one
place means the CLI and the server always behave the same way.
"""
from __future__ import annotations

from pathlib import Path

from ..executor.runtime import DEFAULT_PROFILES_DIR, Executor
from ..registry import load_registry


class RosettaService:
    def __init__(self, registry=None, profiles_dir=DEFAULT_PROFILES_DIR, use_browser=True):
        if registry is None:
            registry = load_registry()
        self.registry = registry
        self.profiles_dir = Path(profiles_dir)

        self._browser = None
        driver_factory = None
        if use_browser:
            from ..executor.browser import PersistentBrowser
            # One browser, reused across every run on this service.
            self._browser = PersistentBrowser()
            driver_factory = self._browser.page

        self.executor = Executor(
            registry=self.registry,
            profiles_dir=self.profiles_dir,
            driver_factory=driver_factory,
        )

    def close(self):
        if self._browser is not None:
            self._browser.close()
            self._browser = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    # ----- the operations agents and the CLI use -----

    def list_actions(self):
        """The full list of standard actions, with their input/output shapes."""
        actions = []
        for action in self.registry:
            actions.append({
                "name": action.name,
                "description": action.description,
                "input_schema": action.input_model.model_json_schema(),
                "output_schema": action.output_model.model_json_schema(),
            })
        return actions

    def list_capabilities(self, site):
        """Which actions a given site supports."""
        profile = self.executor.load_profile(site)
        return {
            "site": profile.site,
            "base_url": profile.base_url,
            "actions": sorted(profile.actions.keys()),
            "notes": profile.notes,
        }

    def known_sites(self):
        sites = []
        for path in self.profiles_dir.glob("*.yaml"):
            sites.append(path.stem)
        return sorted(sites)

    def execute(self, site, action, params):
        result = self.executor.execute(site, action, params)
        return result.model_dump(exclude_none=True)

    def execute_batch(self, site, action, params_list):
        """Run one action over many inputs, reusing the same browser."""
        results = []
        for params in params_list:
            results.append(self.execute(site, action, params))
        return results

    def discover(self, url, **kwargs):
        """Profile a new site from its URL (crawl + AI mapping + validation)."""
        from ..profiler.mapper import LLMMapper
        from ..profiler.service import profile_site

        mapper = kwargs.pop("mapper", None) or LLMMapper()
        result = profile_site(
            url, mapper, registry=self.registry,
            profiles_dir=self.profiles_dir, **kwargs
        )

        review = []
        for proposal in result.review_queue:
            review.append(proposal.model_dump(exclude_none=True))

        return {
            "site": result.profile.site,
            "base_url": result.profile.base_url,
            "capabilities": result.capabilities(),
            "rejected": result.validation.rejected,
            "review_queue": review,
            "profile_path": str(result.yaml_path) if result.yaml_path else None,
        }
