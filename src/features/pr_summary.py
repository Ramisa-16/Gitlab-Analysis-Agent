"""
pr_summary.py — Feature 4: Smart PR Summary
Generates concise, AI-powered summaries for pull/merge requests.
"""

from __future__ import annotations
from datetime import datetime
from src.gitlab_client import GitLabClient
from src.llm_client import LLMClient
from src.logger import get_logger

logger = get_logger("pr_summary")

_SYSTEM = """You are a senior code reviewer writing clear, actionable merge request
summaries. Your summaries help developers quickly understand what changed,
why it matters, and what to look out for in a review."""

_MAX_DIFF_CHARS = 3000  # keep per-MR prompt under token limits


class PRSummary:
    def __init__(self, gl: GitLabClient, llm: LLMClient):
        self.gl  = gl
        self.llm = llm

    def run(self, project_id: int, limit: int = 15) -> str:
        mrs = self.gl.get_merge_requests(project_id, state="all", limit=limit)

        if not mrs:
            logger.warning("No merge requests found for project %s", project_id)
            return _no_data_md()

        logger.info("    Found %d MRs — generating summaries …", len(mrs))

        summaries: list[dict] = []
        total_input = 0
        total_output = 0
        
        for mr in mrs:
            iid   = mr["iid"]
            title = mr.get("title", "")
            logger.info("      MR !%s: %s", iid, title[:60])

            diff  = self.gl.get_mr_diff(project_id, iid)
            notes = self.gl.get_mr_notes(project_id, iid)

            summary_text, usage = self._summarise_mr(mr, diff, notes)
            summaries.append({
                "mr":      mr,
                "summary": summary_text,
            })
            total_input += usage.input_tokens
            total_output += usage.output_tokens

        overall, usage = self._overall_summary(mrs)
        total_input += usage.input_tokens
        total_output += usage.output_tokens
        
        return _build_md(summaries, overall, total_input, total_output)

    # ── Per-MR summary ────────────────────────────────────────────────

    def _summarise_mr(self, mr: dict, diff: list[dict], notes: list[dict]) -> str:
        state      = mr.get("state", "")
        title      = mr.get("title", "")
        desc       = (mr.get("description") or "")[:800]
        author     = (mr.get("author") or {}).get("name", "unknown")
        created    = mr.get("created_at", "")[:10]
        updated    = mr.get("updated_at", "")[:10]
        source_br  = mr.get("source_branch", "")
        target_br  = mr.get("target_branch", "")
        labels     = ", ".join(mr.get("labels") or [])

        # Summarise diff
        diff_summary = _summarise_diff(diff)

        # Summarise comments
        comment_texts = [
            (n.get("body") or "")[:200]
            for n in notes
            if not n.get("system", False)
        ][:10]
        comments_str = "\n".join(f"  - {c}" for c in comment_texts) or "None"

        prompt = f"""Summarise this GitLab Merge Request for a code review team.

**MR Title:** {title}
**State:** {state} | **Author:** {author}
**Branch:** {source_br} → {target_br}
**Created:** {created} | **Updated:** {updated}
**Labels:** {labels or 'None'}

**Description:**
{desc or 'No description provided.'}

**Changed Files (diff summary):**
{diff_summary}

**Review Comments ({len(comment_texts)}):**
{comments_str}

Write a structured summary covering:
1. **Purpose** — What is this MR trying to achieve? (1-2 sentences)
2. **Changes Made** — What was changed, added, or removed? (bullet list)
3. **Files Impacted** — Key files/modules affected
4. **Risk Assessment** — Low/Medium/High + brief reason
5. **Review Focus Areas** — What reviewers should pay special attention to
6. **Status & Next Steps** — What needs to happen for this to be merged?

Be concise, specific, and technical."""

        return self.llm.complete(prompt, system=_SYSTEM, max_tokens=1000)

    # ── Overall portfolio summary ─────────────────────────────────────

    def _overall_summary(self, mrs: list[dict]) -> str:
        open_mrs   = [m for m in mrs if m.get("state") == "opened"]
        merged_mrs = [m for m in mrs if m.get("state") == "merged"]
        closed_mrs = [m for m in mrs if m.get("state") == "closed"]

        titles_open   = [m.get("title", "") for m in open_mrs[:10]]
        titles_merged = [m.get("title", "") for m in merged_mrs[:10]]

        prompt = f"""Given this repository's merge request portfolio:

**Open MRs ({len(open_mrs)}):**
{chr(10).join(f'- {t}' for t in titles_open) or 'None'}

**Recently Merged ({len(merged_mrs)}):**
{chr(10).join(f'- {t}' for t in titles_merged) or 'None'}

**Closed/Declined ({len(closed_mrs)}):** {len(closed_mrs)}

Provide:
1. **Portfolio Health** — Are there too many open MRs? Stale ones?
2. **Trends** — What types of changes is the team making most?
3. **Bottlenecks** — Any signs of review delays or stuck MRs?
4. **Recommendations** — 2-3 actionable suggestions

Keep it to 150 words or less."""

        return self.llm.complete(prompt, system=_SYSTEM, max_tokens=400)


# ── Helpers ───────────────────────────────────────────────────────────

def _summarise_diff(diff: list[dict]) -> str:
    if not diff:
        return "No diff available."

    lines = []
    total_added   = 0
    total_removed = 0

    for d in diff[:20]:  # cap files shown
        fname    = d.get("new_path") or d.get("old_path") or "unknown"
        added    = (d.get("diff") or "").count("\n+")
        removed  = (d.get("diff") or "").count("\n-")
        total_added   += added
        total_removed += removed
        lines.append(f"  {fname} (+{added} / -{removed})")

    if len(diff) > 20:
        lines.append(f"  … and {len(diff) - 20} more files")

    header = f"Files changed: {len(diff)} | Lines +{total_added} / -{total_removed}\n"
    return header + "\n".join(lines)


def _state_badge(state: str) -> str:
    badges = {
        "opened": "🟡 Open",
        "merged": "🟢 Merged",
        "closed": "🔴 Closed",
    }
    return badges.get(state, state.upper())


def _risk_badge(summary: str) -> str:
    summary_lower = summary.lower()
    if "high risk" in summary_lower or "risk: high" in summary_lower:
        return "🔴 High"
    elif "medium risk" in summary_lower or "risk: medium" in summary_lower:
        return "🟡 Medium"
    return "🟢 Low"


def _no_data_md() -> str:
    ts = datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")
    return f"""# 🔀 Smart PR Summary Report

> Generated by Analysis Agent on {ts}

_No merge requests found in this repository._
"""


def _build_md(summaries: list[dict], overall: str, total_input: int = 0, total_output: int = 0) -> str:
    ts = datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")

    # Stats
    total  = len(summaries)
    states = {}
    for s in summaries:
        st = s["mr"].get("state", "unknown")
        states[st] = states.get(st, 0) + 1

    stats_rows = "\n".join(
        f"| {state.title()} | {count} |"
        for state, count in states.items()
    )

    # Individual MR sections
    mr_sections = []
    for s in summaries:
        mr     = s["mr"]
        iid    = mr.get("iid", "?")
        title  = mr.get("title", "Untitled")
        state  = mr.get("state", "")
        author = (mr.get("author") or {}).get("name", "unknown")
        src    = mr.get("source_branch", "")
        tgt    = mr.get("target_branch", "")
        url    = mr.get("web_url", "")
        labels = ", ".join(mr.get("labels") or [])

        mr_sections.append(f"""---

### !{iid} — {title}

| Field | Value |
|-------|-------|
| Status | {_state_badge(state)} |
| Author | {author} |
| Branch | `{src}` → `{tgt}` |
| Labels | {labels or '_None_'} |
| Risk | {_risk_badge(s['summary'])} |
| Link | {url or 'N/A'} |

{s['summary']}
""")

    return f"""# 🔀 Smart PR Summary Report

> 🤖 Generated by Analysis Agent on {ts}

## Portfolio Overview

| State | Count |
|-------|-------|
{stats_rows}
| **Total** | **{total}** |

---

## 🧠 Portfolio Health Analysis

{overall}

---

## 📋 Individual MR Summaries

{''.join(mr_sections)}

---

## 📈 Token Usage

| Metric | Count |
|--------|-------|
| Input Tokens | {total_input:,} |
| Output Tokens | {total_output:,} |
| Total Tokens | {total_input + total_output:,} |

---

*AI-generated summaries. Always verify against the actual diff before merging.*
"""
