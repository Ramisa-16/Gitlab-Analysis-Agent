"""
daily_summary.py — Feature 3: Daily AI Summary
Summarises recent repository activity into a concise digest.
"""

from __future__ import annotations
from datetime import datetime, timezone, timedelta
from src.gitlab_client import GitLabClient
from src.llm_client import LLMClient
from src.logger import get_logger

logger = get_logger("daily_summary")

_SYSTEM = """You are a technical project manager writing a clear, concise daily
digest of repository activity. Your summaries are factual, well-structured,
and highlight what matters most to the team."""


class DailySummary:
    def __init__(self, gl: GitLabClient, llm: LLMClient):
        self.gl  = gl
        self.llm = llm

    def run(self, project_id: int, ref: str, days: int = 7) -> str:
        since = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()

        commits = self.gl.get_commits(project_id, ref=ref, limit=50)
        mrs     = self.gl.get_merge_requests(project_id, state="all", limit=20)
        issues  = self.gl.get_issues(project_id, state="all", limit=20)
        events  = self.gl.get_events(project_id, limit=50)

        # Filter to recent activity
        recent_commits = _filter_recent(commits, since, "created_at")
        recent_mrs     = _filter_recent(mrs,     since, "updated_at")
        recent_issues  = _filter_recent(issues,  since, "updated_at")

        logger.info(
            "    Activity (last %dd): %d commits, %d MRs, %d issues",
            days, len(recent_commits), len(recent_mrs), len(recent_issues),
        )

        prompt = _build_prompt(recent_commits, recent_mrs, recent_issues, events, days)
        summary, usage = self.llm.complete(prompt, system=_SYSTEM)

        return _build_md(summary, recent_commits, recent_mrs, recent_issues, days, usage.input_tokens, usage.output_tokens)


# ── Helpers ───────────────────────────────────────────────────────────

def _filter_recent(items: list[dict], since: str, date_key: str) -> list[dict]:
    return [
        item for item in items
        if (item.get(date_key) or "") >= since
    ]


def _fmt_commits(commits: list[dict]) -> str:
    if not commits:
        return "None"
    lines = []
    for c in commits[:20]:
        sha    = (c.get("short_id") or c.get("id", ""))[:8]
        msg    = (c.get("title") or "").strip()[:80]
        author = c.get("author_name", "unknown")
        date   = c.get("created_at", "")[:10]
        lines.append(f"  - [{sha}] {msg} (@{author}, {date})")
    return "\n".join(lines)


def _fmt_mrs(mrs: list[dict]) -> str:
    if not mrs:
        return "None"
    lines = []
    for mr in mrs[:15]:
        state  = mr.get("state", "")
        title  = (mr.get("title") or "").strip()[:80]
        author = (mr.get("author") or {}).get("name", "unknown")
        date   = mr.get("updated_at", "")[:10]
        lines.append(f"  - [{state.upper()}] {title} (@{author}, {date})")
    return "\n".join(lines)


def _fmt_issues(issues: list[dict]) -> str:
    if not issues:
        return "None"
    lines = []
    for iss in issues[:15]:
        state  = iss.get("state", "")
        title  = (iss.get("title") or "").strip()[:80]
        author = (iss.get("author") or {}).get("name", "unknown")
        labels = ", ".join(iss.get("labels") or [])
        date   = iss.get("updated_at", "")[:10]
        lines.append(
            f"  - [{state.upper()}] {title} (@{author}, {date})"
            + (f" [{labels}]" if labels else "")
        )
    return "\n".join(lines)


def _build_prompt(
    commits: list[dict],
    mrs: list[dict],
    issues: list[dict],
    events: list[dict],
    days: int,
) -> str:
    # Unique contributors
    contributors = list({c.get("author_name", "") for c in commits} |
                        {(mr.get("author") or {}).get("name", "") for mr in mrs})
    contributors = [c for c in contributors if c]

    return f"""Write a concise daily activity digest for the last {days} days.

**Commits ({len(commits)}):**
{_fmt_commits(commits)}

**Merge Requests ({len(mrs)}):**
{_fmt_mrs(mrs)}

**Issues ({len(issues)}):**
{_fmt_issues(issues)}

**Active Contributors:** {', '.join(contributors[:10]) or 'None'}

Please write a digest with these sections:
1. **Executive Summary** (2-3 sentences, what was the main focus?)
2. **Key Highlights** (top 3-5 notable changes/events)
3. **Commits Breakdown** (group by theme/area, trends)
4. **Merge Requests Status** (what was merged, pending, reviewed)
5. **Issues & Bugs** (opened, closed, high-priority items)
6. **Team Activity** (who was most active, collaboration patterns)
7. **Action Items** (what needs attention next)

Be specific, factual, and keep the tone professional but friendly."""


def _build_md(
    summary: str,
    commits: list[dict],
    mrs: list[dict],
    issues: list[dict],
    days: int,
    total_input: int = 0,
    total_output: int = 0,
) -> str:
    ts = datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")
    period_start = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%d")
    period_end   = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    open_mrs   = [m for m in mrs if m.get("state") == "opened"]
    merged_mrs = [m for m in mrs if m.get("state") == "merged"]
    open_iss   = [i for i in issues if i.get("state") == "opened"]
    closed_iss = [i for i in issues if i.get("state") == "closed"]

    return f"""# 📅 Daily AI Repository Summary

> 🤖 Generated by Analysis Agent on {ts}
> **Period:** {period_start} → {period_end} (last {days} days)

---

## 📈 Activity Snapshot

| Metric | Count |
|--------|-------|
| Total Commits | {len(commits)} |
| Merge Requests (Open) | {len(open_mrs)} |
| Merge Requests (Merged) | {len(merged_mrs)} |
| Issues (Open) | {len(open_iss)} |
| Issues (Closed) | {len(closed_iss)} |

---

## 🤖 AI-Generated Digest

{summary}

---

## 📋 Raw Activity Log

### Recent Commits
{_fmt_commits(commits) or '_No commits in this period_'}

### Merge Requests
{_fmt_mrs(mrs) or '_No MR activity in this period_'}

### Issues
{_fmt_issues(issues) or '_No issue activity in this period_'}

---

## 📈 Token Usage

| Metric | Count |
|--------|-------|
| Input Tokens | {total_input:,} |
| Output Tokens | {total_output:,} |
| Total Tokens | {total_input + total_output:,} |

---

*Summary generated from live GitLab data. Refresh daily for the latest activity.*
"""
