# 🤖 Analysis Agent

An AI-powered GitLab repository analysis agent that automatically generates 5 types of analysis reports and commits them to a dedicated branch.

---

## ✨ Features

| # | Feature | Output File | Description |
|---|---------|-------------|-------------|
| 1 | 📝 **Commit Message Improver** | `commit_suggestions.md` | Reviews recent commits, rates quality, provides improved versions |
| 2 | 🏷️ **Smart Repo Tagging** | `repo_tags.md` | Analyses stack & auto-applies GitLab topic tags |
| 3 | 📅 **Daily AI Summary** | `daily_summary.md` | Digest of recent commits, MRs, and issue activity |
| 4 | 🔀 **Smart PR Summary** | `pr_summaries.md` | AI summaries of all MRs with risk assessment |
| 5 | 📋 **Release Notes Generator** | `release_notes.md` | Keep-a-Changelog formatted release notes |

---

## 📁 Project Structure

```
analysis_agent/
├── run.py                          ← Entry point
├── .env                            ← GitLab + LLM config
├── requirements.txt
├── Dockerfile
├── docker-compose.yml
└── src/
    ├── __init__.py
    ├── config.py                   ← Config loader + LLM setup wizard
    ├── gitlab_client.py            ← GitLab API v4 wrapper
    ├── llm_client.py               ← Unified LLM client (Anthropic/OpenAI/Gemini)
    ├── analyzer.py                 ← Main orchestrator
    ├── logger.py                   ← Colored logger
    └── features/
        ├── __init__.py
        ├── commit_improver.py      ← Feature 1
        ├── repo_tagger.py          ← Feature 2
        ├── daily_summary.py        ← Feature 3
        ├── pr_summary.py           ← Feature 4
        └── release_notes.py        ← Feature 5
```

---

## 🚀 Quick Start

### 1. Clone / Copy the project

```bash
cd analysis_agent
```

### 2. Create a virtual environment

```bash
python -m venv .venv

# Windows
.venv\Scripts\activate

# macOS/Linux
source .venv/bin/activate
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Configure `.env`

Edit `.env`:

```env
GITLAB_URL=http://127.0.0.1:9090
GITLAB_TOKEN=your-gitlab-personal-access-token

# Optional: restrict to one group
GITLAB_GROUP=

# 0 = commit results, 1 = dry run (no commits)
DRY_RUN=0

# Branch where reports are committed
ANALYSIS_BRANCH=auto-analysis

# LLM — fill ONE of these sets:
GEMINI_API_KEY=your-key-here
GEMINI_MODEL=gemini-2.5-flash
```

### 5. Run

```bash
python run.py
```

On first run, if no LLM key is found, you'll be prompted:

```
┌─────────────────────────────────────────────┐
│   No LLM provider configured.               │
│   Please choose one:                        │
│   1) Anthropic  (Claude)                    │
│   2) OpenAI     (GPT)                       │
│   3) Gemini     (Google)                    │
└─────────────────────────────────────────────┘
  Enter choice [1/2/3]: 3
  Enter your GEMINI API key: ••••••••••••••
  Model name [gemini-2.5-flash]:
  ✅  Saved to .env
```

---

## ⚙️ Configuration Reference

| Variable | Default | Description |
|----------|---------|-------------|
| `GITLAB_URL` | — | GitLab instance URL |
| `GITLAB_TOKEN` | — | Personal access token (needs `api` scope) |
| `GITLAB_GROUP` | _(empty)_ | Restrict to a group. Empty = all accessible projects |
| `DRY_RUN` | `0` | Set to `1` to skip commits |
| `ANALYSIS_BRANCH` | `auto-analysis` | Branch name for output |
| `LLM_PROVIDER` | _(auto)_ | `anthropic` / `openai` / `gemini` |
| `LLM_API_KEY` | _(auto)_ | Persisted after first run |
| `LLM_MODEL` | _(auto)_ | Persisted after first run |

---

## 🔄 How It Works

```
For each GitLab project:
  1. Check if branch 'auto-analysis' exists
     → YES: skip (preserves existing analysis)
     → NO:  continue

  2. Run all 5 features in parallel:
     ├── Commit Message Improver  → commit_suggestions.md
     ├── Smart Repo Tagging       → repo_tags.md  (+ applies topics via API)
     ├── Daily AI Summary         → daily_summary.md
     ├── Smart PR Summary         → pr_summaries.md
     └── Release Notes Generator  → release_notes.md

  3. Create branch 'auto-analysis' from default branch
  4. Commit all .md files to .analysis/ folder
  5. Done ✅
```

---

## 🐳 Docker Usage

```bash
# Build and run
docker-compose up --build

# Just run (if already built)
docker-compose up
```

---

## 🛠️ Supported LLM Providers

| Provider | Models | ENV Key |
|----------|--------|---------|
| **Gemini** | `gemini-2.5-flash`, `gemini-1.5-pro` | `GEMINI_API_KEY` |
| **Anthropic** | `claude-haiku-4-5`, `claude-sonnet-*` | `ANTHROPIC_API_KEY` |
| **OpenAI** | `gpt-4o-mini`, `gpt-4o` | `OPENAI_API_KEY` |

---

## 📌 GitLab Token Permissions Required

Your `GITLAB_TOKEN` needs these scopes:
- `api` — read/write access to all endpoints
- `read_repository` — read repo content
- `write_repository` — create branches and commit files

---

## 🤝 Related Agents

This agent is part of a suite:
- **README Agent** — Generates `README.md` for repos missing one
- **QA Agent** — Generates test cases and code analysis reports
- **Analysis Agent** (this) — Commit analysis, tagging, summaries, PR reviews, release notes
