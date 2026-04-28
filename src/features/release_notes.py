"""
release_notes.py — Feature 5: Release Notes Generator
Generates Keep-a-Changelog formatted release notes from commits & MRs.
"""

from __future__ import annotations
from datetime import datetime, timezone, timedelta
from src.gitlab_client import GitLabClient
from src.llm_client import LLMClient
from src.logger import get_logger

logger = get_logger("release_notes")

_SYSTEM = """You are a technical writer creating professional release notes following
the Keep-a-Changelog (https://keepachangelog.com) format. You group changes into
the correct categories: Added, Changed, Deprecated, Removed, Fixed, Security.
You write for a developer audience — be specific and accurate."""

# Conventional commit type → changelog category
_TYPE_MAP = {
    "feat":     "Added",
    "feature":  "Added",
    "fix":      "Fixed",
    "bugfix":   "Fixed",
    "hotfix":   "Fixed",
    "docs":     "Changed",
    "style":    "Changed",
    "refactor": "Changed",
    "perf":     "Changed",
    "build":    "Changed",
    "ci":       "Changed",
    "chore":    "Changed",
    "test":     "Changed",
    "revert":   "Removed",
    "remove":   "Removed",
    "delete":   "Removed",
    "deprecate":"Deprecated",
    "security": "Security",
    "sec":      "Security",
    "breaking": "Changed",
}


class ReleaseNotesGenerator:
    def __init__(self, gl: GitLabClient, llm: LLMClient):
        self.gl  = gl
        self.llm = llm

    def run(self, project_id: int, ref: str) -> str:
        tags     = self.gl.get_tags(project_id)
        releases = self.gl.get_releases(project_id)
        commits  = self.gl.get_commits(project_id, ref=ref, limit=100)
        mrs      = self.gl.get_merge_requests(project_id, state="merged", limit=30)

        # Determine "since" reference
        since_tag, since_date = _find_since(tags)
        logger.info(
            "    Generating notes since: %s (%s)",
            since_tag or "beginning", since_date or "all time",
        )

        # Filter commits/MRs since last release
        recent_commits = _filter_since(commits, since_date, "created_at")
        recent_mrs     = _filter_since(mrs,     since_date, "merged_at")

        if not recent_commits and not recent_mrs:
            recent_commits = commits[:30]

        # Pre-categorise commits by conventional type
        pre_cats = _pre_categorise(recent_commits)

        prompt = _build_prompt(recent_commits, recent_mrs, pre_cats, since_tag)
        release_body, usage = self.llm.complete(prompt, system=_SYSTEM, max_tokens=2000)

        return _build_md(release_body, recent_commits, recent_mrs, tags, releases, since_tag, since_date, usage.input_tokens, usage.output_tokens)


# ── Helpers ───────────────────────────────────────────────────────────

def _find_since(tags: list[dict]) -> tuple[str | None, str | None]:
    """Return (tag_name, iso_date) of the most recent tag, or (None, None)."""
    if not tags:
        # Fall back to 30 days
        d = (datetime.now(timezone.utc) - timedelta(days=30)).isoformat()
        return None, d
    latest = tags[0]
    tag_name = latest.get("name", "")
    commit   = latest.get("commit") or {}
    date     = commit.get("created_at") or commit.get("authored_date") or ""
    return tag_name, date


def _filter_since(items: list[dict], since: str | None, date_key: str) -> list[dict]:
    if not since:
        return items
    return [i for i in items if (i.get(date_key) or "") >= since]


def _pre_categorise(commits: list[dict]) -> dict[str, list[str]]:
    """Group commit titles by changelog category using conventional commit prefixes."""
    cats: dict[str, list[str]] = {
        "Added": [], "Changed": [], "Deprecated": [],
        "Removed": [], "Fixed": [], "Security": [], "Other": [],
    }
    import re
    for c in commits:
        title = (c.get("title") or "").strip()
        match = re.match(r'^(\w+)(?:\([\w/-]+\))?[!:]?\s*(.+)', title)
        if match:
            prefix  = match.group(1).lower()
            message = match.group(2)
            cat     = _TYPE_MAP.get(prefix, "Other")
        else:
            message = title
            cat     = "Other"
        if message:
            cats[cat].append(message)
    return {k: v for k, v in cats.items() if v}


def _build_prompt(
    commits: list[dict],
    mrs: list[dict],
    pre_cats: dict[str, list[str]],
    since_tag: str | None,
) -> str:
    commit_lines = "\n".join(
        f"  - {c.get('title', '').strip()} (by {c.get('author_name', 'unknown')}, {c.get('created_at','')[:10]})"
        for c in commits[:50]
    ) or "None"

    mr_lines = "\n".join(
        f"  - {m.get('title','').strip()} (by {(m.get('author') or {}).get('name','unknown')}, merged {m.get('merged_at','')[:10]})"
        for m in mrs[:20]
    ) or "None"

    pre_cat_str = ""
    for cat, items in pre_cats.items():
        pre_cat_str += f"\n**{cat} (auto-detected):**\n"
        pre_cat_str += "\n".join(f"  - {i}" for i in items[:10])

    version_hint = f"since tag {since_tag}" if since_tag else "for all recent changes"

    return f"""Generate professional release notes {version_hint}.

**Commits ({len(commits)}):**
{commit_lines}

**Merged MRs ({len(mrs)}):**
{mr_lines}

**Pre-categorised changes (conventional commits):**
{pre_cat_str or 'None detected'}

Write release notes in Keep-a-Changelog format with these sections (only include sections that have content):
- **Added** — new features
- **Changed** — changes to existing functionality
- **Deprecated** — soon-to-be removed features
- **Removed** — removed features
- **Fixed** — bug fixes
- **Security** — security fixes

Rules:
1. Each bullet must be a complete, meaningful sentence.
2. Group related commits together, not one bullet per commit.
3. Skip trivial changes (whitespace, typos unless significant).
4. Highlight breaking changes with ⚠️ **BREAKING:**
5. Be specific about what changed and why it matters.
6. After the categorised section, add a **Contributors** subsection listing authors.

Do NOT include a version number or date — those will be added by the template."""


def _build_md(
    release_body: str,
    commits: list[dict],
    mrs: list[dict],
    tags: list[dict],
    releases: list[dict],
    since_tag: str | None,
    since_date: str | None,
    total_input: int = 0,
    total_output: int = 0,
) -> str:
    ts = datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")
    today = datetime.utcnow().strftime("%Y-%m-%d")

    # Determine next version hint
    if tags:
        latest_ver = tags[0].get("name", "0.0.0").lstrip("v")
        parts = latest_ver.split(".")
        try:
            parts[-1] = str(int(parts[-1]) + 1)
            next_ver = ".".join(parts)
        except ValueError:
            next_ver = "next"
    else:
        next_ver = "1.0.0"

    # Past releases table
    release_rows = "\n".join(
        f"| {r.get('tag_name','?')} | {r.get('released_at','')[:10]} | "
        f"{(r.get('description') or '')[:60]}… |"
        for r in releases[:5]
    ) or "| — | — | — |"

    # Tag history
    tag_rows = "\n".join(
        f"| {t.get('name','?')} | "
        f"{(t.get('commit') or {}).get('created_at','')[:10]} | "
        f"{(t.get('message') or t.get('commit',{}).get('title',''))[:60]} |"
        for t in tags[:8]
    ) or "| — | — | — |"

    return f"""# 📋 Release Notes

> 🤖 Generated by Analysis Agent on {ts}
> **Changes since:** {since_tag or 'beginning of project'} ({since_date[:10] if since_date else 'all time'})

---

## [Unreleased] — {today}

> **Suggested next version:** `v{next_ver}`

{release_body}

---

## 📊 Change Statistics

| Metric | Count |
|--------|-------|
| Commits included | {len(commits)} |
| Merged MRs included | {len(mrs)} |
| Unique contributors | {len({c.get('author_name','') for c in commits})} |

---

## 🏷️ Version History

### Releases
| Version | Date | Notes |
|---------|------|-------|
{release_rows}

### Tags
| Tag | Date | Message |
|-----|------|---------|
{tag_rows}

---

## 📈 Token Usage

| Metric | Count |
|--------|-------|
| Input Tokens | {total_input:,} |
| Output Tokens | {total_output:,} |
| Total Tokens | {total_input + total_output:,} |

---

## 📌 How to Use These Notes

1. Copy the **[Unreleased]** section above to your `CHANGELOG.md`
2. Replace `[Unreleased]` with the actual version tag (e.g., `[{next_ver}] — {today}`)
3. Tag the release: `git tag -a v{next_ver} -m "Release v{next_ver}"`
4. Push tags: `git push origin v{next_ver}`

---

*Auto-generated from commits and merge requests. Review before publishing.*
"""
