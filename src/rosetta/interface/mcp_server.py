"""The MCP server: how an AI agent talks to Rosetta.

It offers four tools:
  list_actions()                  - the standard actions and their shapes
  list_capabilities(site)         - which actions a site supports
  execute(site, action, params)   - run an action, get standard output back
  discover(url)                   - profile a new site from its URL

Run it with:  python -m rosetta.interface.mcp_server
"""
from __future__ import annotations

from .service import RosettaService


def build_server():
    from mcp.server.fastmcp import FastMCP

    server = FastMCP("rosetta")

    @server.tool()
    def list_actions():
        """List the standard actions (with input/output shapes) that every
        profiled site speaks the same way."""
        return RosettaService(use_browser=False).list_actions()

    @server.tool()
    def list_capabilities(site):
        """List the actions a given site supports, with notes."""
        return RosettaService(use_browser=False).list_capabilities(site)

    @server.tool()
    def execute(site, action, params):
        """Run an action on a site. The input is checked, and the result is put
        into the standard shape, so it looks the same across all sites."""
        return RosettaService(use_browser=True).execute(site, action, params)

    @server.tool()
    def discover(url):
        """Visit a URL, figure out which actions it supports, test them, and save
        a profile. Returns the site's capabilities plus any new-action ideas that
        need review."""
        return RosettaService(use_browser=True).discover(url)

    return server


def main():
    build_server().run()


if __name__ == "__main__":
    main()
