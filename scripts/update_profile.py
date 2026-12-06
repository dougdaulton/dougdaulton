"""Rebuild the generated parts of the profile from projects.yml.

* README.md, between PROJECTS markers: public projects, with links.
* README.md, between RELEASES markers: the newest release of each public
  project's repo (empty, so the section stays hidden, until one exists).
* WORKING-ON.md, between COMING markers: projects that aren't public yet,
  without links.

A repo counts as public when the GitHub API returns it to the workflow's own
token, which can't see any private repo but this one. Any other API error
stops the run before a file is written, so an outage never empties the lists.
"""

from __future__ import annotations

import json
import os
import pathlib
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime

import yaml

ROOT = pathlib.Path(__file__).resolve().parent.parent
API = "https://api.github.com"
MAX_RELEASES = 5


def api_get(path: str) -> dict | None:
    """GET an API path. Returns None on 404, raises on any other error."""
    req = urllib.request.Request(API + path)
    req.add_header("Accept", "application/vnd.github+json")
    token = os.environ.get("GH_TOKEN")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.load(resp)
    except urllib.error.HTTPError as err:
        if err.code == 404:
            return None
        raise


def is_public(repo: str) -> bool:
    data = api_get(f"/repos/{repo}")
    return bool(data) and not data.get("private", True)


def latest_release(repo: str) -> dict | None:
    return api_get(f"/repos/{repo}/releases/latest")


def load_projects() -> list[dict]:
    data = yaml.safe_load((ROOT / "projects.yml").read_text())
    groups = []
    for group in data["groups"]:
        projects = [p for p in group.get("projects", []) if p.get("show", True)]
        groups.append({"name": group["name"], "projects": projects})
    return groups


def home(project: dict) -> str:
    return project.get("link") or f"https://github.com/{project['repo']}"


def render_public(groups: list[dict]) -> str:
    blocks = []
    for group in groups:
        lines = [f"- [{p['name']}]({home(p)}): {p['description']}" for p in group["projects"]]
        if lines:
            blocks.append(f"**{group['name']}**\n" + "\n".join(lines))
    return "\n\n".join(blocks)


def render_coming(groups: list[dict]) -> str:
    blocks = []
    for group in groups:
        lines = [f"- **{p['name']}**: {p['description']}" for p in group["projects"]]
        if lines:
            blocks.append(f"### {group['name']}\n\n" + "\n".join(lines))
    return "\n\n".join(blocks) or "Everything I'm working on is public now. See the [main page](README.md)."


def render_releases(releases: list[tuple[dict, dict]]) -> str:
    if not releases:
        return ""
    releases.sort(key=lambda pr: pr[1]["published_at"], reverse=True)
    lines = []
    for project, rel in releases[:MAX_RELEASES]:
        when = datetime.fromisoformat(rel["published_at"].replace("Z", "+00:00"))
        title = rel.get("name") or rel["tag_name"]
        lines.append(f"- {project['name']}: [{title}]({rel['html_url']}), {when:%b %-d, %Y}")
    return "## Recent releases\n\n" + "\n".join(lines)


def replace_between(text: str, tag: str, body: str) -> str:
    pattern = re.compile(rf"(<!-- {tag}:START[^>]*-->)(.*?)(<!-- {tag}:END -->)", re.S)
    if not pattern.search(text):
        sys.exit(f"Missing {tag} markers")
    inner = f"\n{body}\n" if body else "\n"
    return pattern.sub(lambda m: m.group(1) + inner + m.group(3), text, count=1)


def main() -> None:
    groups = load_projects()
    public, coming, releases = [], [], []
    for group in groups:
        pub = {"name": group["name"], "projects": []}
        com = {"name": group["name"], "projects": []}
        for project in group["projects"]:
            if is_public(project["repo"]):
                pub["projects"].append(project)
                rel = latest_release(project["repo"])
                if rel:
                    releases.append((project, rel))
            else:
                com["projects"].append(project)
        public.append(pub)
        coming.append(com)

    readme = ROOT / "README.md"
    text = replace_between(readme.read_text(), "PROJECTS", render_public(public))
    text = replace_between(text, "RELEASES", render_releases(releases))
    readme.write_text(text)

    page = ROOT / "WORKING-ON.md"
    page.write_text(replace_between(page.read_text(), "COMING", render_coming(coming)))


if __name__ == "__main__":
    main()
