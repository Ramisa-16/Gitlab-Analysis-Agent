"""
repo_tagger.py — Feature 2: Smart Repo Tagging
Analyses project structure, languages, and dependencies to generate
meaningful GitLab topic tags.
"""

from __future__ import annotations
import json
from datetime import datetime
from src.gitlab_client import GitLabClient
from src.llm_client import LLMClient
from src.logger import get_logger

logger = get_logger("repo_tagger")

_SYSTEM = """You are a software project classifier. You analyse repository metadata,
file structures, and dependencies to assign accurate, concise topic tags.
Tags should be lowercase, hyphenated (no spaces), and highly relevant."""

_DEP_FILES = {
    "package.json":       "nodejs",
    "requirements.txt":   "python",
    "Pipfile":            "python",
    "pyproject.toml":     "python",
    "pom.xml":            "java",
    "build.gradle":       "java",
    "Cargo.toml":         "rust",
    "go.mod":             "go",
    "composer.json":      "php",
    "Gemfile":            "ruby",
    "*.csproj":           "dotnet",
    "Dockerfile":         "docker",
    "docker-compose.yml": "docker",
    "docker-compose.yaml":"docker",
    ".github":            "github-actions",
    ".gitlab-ci.yml":     "gitlab-ci",
    "k8s":                "kubernetes",
    "helm":               "helm",
    "terraform":          "terraform",
    "ansible":            "ansible",
}


class RepoTagger:
    def __init__(self, gl: GitLabClient, llm: LLMClient):
        self.gl  = gl
        self.llm = llm

    def run(self, project_id: int, ref: str, project: dict) -> dict:
        """Returns dict with 'topics' (list), 'markdown' (str), and 'tokens' (TokenUsage)."""

        # Gather signals
        languages   = self.gl.get_project_languages(project_id)
        tree        = self.gl.get_tree(project_id, ref=ref, recursive=False)
        tree_names  = [item["name"] for item in tree]

        dep_hints   = _detect_dep_hints(tree_names)
        description = project.get("description") or ""
        name        = project.get("name", "")
        existing    = project.get("topics", []) or []

        # Read key dependency files for richer context
        dep_content = _read_dep_files(self.gl, project_id, ref, tree_names)

        prompt = f"""Analyse this GitLab repository and generate 5-10 relevant topic tags.

**Repository Info:**
- Name: {name}
- Description: {description}
- Existing topics: {existing}

**Detected Languages (by %%):**
{json.dumps(languages, indent=2)}

**Root-level files/folders:**
{', '.join(tree_names[:40])}

**Dependency/config hints:**
{', '.join(dep_hints) if dep_hints else 'None detected'}

**Dependency file excerpts:**
{dep_content[:1500] if dep_content else 'N/A'}

**Instructions:**
1. Generate 5-10 topic tags. Each tag: lowercase, hyphenated, no spaces.
2. Include: primary language, framework(s), project type, domain/purpose, infrastructure tools.
3. Do NOT repeat existing topics: {existing}
4. Respond ONLY with a JSON object in this exact format (no markdown, no extra text):
{{"topics": ["tag1", "tag2", "tag3"], "rationale": {{"tag1": "reason", "tag2": "reason"}}}}"""

        raw, usage = self.llm.complete(prompt, system=_SYSTEM)
        parsed = _parse_llm_json(raw)

        topics   = parsed.get("topics", [])
        rationale = parsed.get("rationale", {})

        # Merge with existing (deduplicated)
        all_topics = list(dict.fromkeys(existing + topics))

        md = _build_md(name, languages, dep_hints, existing, topics, all_topics, rationale, usage.input_tokens, usage.output_tokens)
        return {"topics": all_topics, "markdown": md}


# ── Helpers ───────────────────────────────────────────────────────────

def _detect_dep_hints(tree_names: list[str]) -> list[str]:
    hints = []
    for fname, tag in _DEP_FILES.items():
        clean = fname.lstrip("*")
        if any(n == clean or n.endswith(clean) for n in tree_names):
            hints.append(tag)
    return list(set(hints))


def _read_dep_files(gl: GitLabClient, pid: int, ref: str, tree_names: list[str]) -> str:
    priority = ["package.json", "requirements.txt", "pyproject.toml",
                "pom.xml", "Cargo.toml", "go.mod", "composer.json"]
    out = []
    for fname in priority:
        if fname in tree_names:
            content = gl.get_file_content(pid, fname, ref=ref)
            if content:
                out.append(f"--- {fname} ---\n{content[:500]}")
    return "\n\n".join(out)


def _parse_llm_json(raw: str) -> dict:
    import re
    # Strip markdown fences
    raw = re.sub(r"```(?:json)?", "", raw).strip().rstrip("`").strip()
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        # Try to extract JSON object
        match = re.search(r'\{.*\}', raw, re.DOTALL)
        if match:
            try:
                return json.loads(match.group())
            except Exception:
                pass
    logger.warning("Could not parse LLM JSON response — using empty tags")
    return {"topics": [], "rationale": {}}


def _build_md(
    name: str,
    languages: dict,
    dep_hints: list[str],
    existing: list[str],
    new_tags: list[str],
    all_tags: list[str],
    rationale: dict,
    total_input: int = 0,
    total_output: int = 0,
) -> str:
    ts = datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")
    lang_rows = "\n".join(
        f"| {lang} | {pct:.1f}% |" for lang, pct in list(languages.items())[:10]
    ) or "| N/A | — |"

    rationale_rows = "\n".join(
        f"| `{tag}` | {reason} |"
        for tag, reason in rationale.items()
    ) or "| — | — |"

    return f"""# 🏷️ Smart Repo Tagging Report

> 🤖 Generated by Analysis Agent on {ts}

## Project: {name}

---

## 📊 Language Breakdown

| Language | Percentage |
|----------|------------|
{lang_rows}

---

## 🔍 Detected Stack Hints

{', '.join(f'`{h}`' for h in dep_hints) if dep_hints else '_None auto-detected_'}

---

## 🏷️ Tags Applied

### Previously Existing Topics
{', '.join(f'`{t}`' for t in existing) if existing else '_None_'}

### Newly Generated Tags
{', '.join(f'`{t}`' for t in new_tags) if new_tags else '_None generated_'}

### ✅ Final Combined Topics (applied to GitLab)
{', '.join(f'`{t}`' for t in all_tags) if all_tags else '_None_'}

---

## 📋 Tag Rationale

| Tag | Reason |
|-----|--------|
{rationale_rows}

---

## 📈 Token Usage

| Metric | Count |
|--------|-------|
| Input Tokens | {total_input:,} |
| Output Tokens | {total_output:,} |
| Total Tokens | {total_input + total_output:,} |

---

*Tags have been applied directly to the GitLab project via API.*
"""
