"""
analyzer.py — Orchestrates all 5 analysis features per project.
"""

from __future__ import annotations
from src.logger import get_logger
from src.gitlab_client import GitLabClient
from src.llm_client import LLMClient
from src.features.commit_improver import CommitImprover
from src.features.repo_tagger import RepoTagger
from src.features.daily_summary import DailySummary
from src.features.pr_summary import PRSummary
from src.features.release_notes import ReleaseNotesGenerator

logger = get_logger("analyzer")

_COMMIT_MESSAGE = "[Analysis Agent] 🤖 Auto-generated analysis reports"


class AnalysisAgent:
    def __init__(
        self,
        gl_client: GitLabClient,
        llm_client: LLMClient,
        branch: str = "auto-analysis",
        dry_run: bool = False,
    ):
        self.gl      = gl_client
        self.llm     = llm_client
        self.branch  = branch
        self.dry_run = dry_run

        # Instantiate feature modules
        self.commit_improver    = CommitImprover(gl_client, llm_client)
        self.repo_tagger        = RepoTagger(gl_client, llm_client)
        self.daily_summary      = DailySummary(gl_client, llm_client)
        self.pr_summary         = PRSummary(gl_client, llm_client)
        self.release_notes_gen  = ReleaseNotesGenerator(gl_client, llm_client)

    # ── Public ────────────────────────────────────────────────────────

    def run(self, project: dict) -> str:
        """
        Returns 'success', 'skipped', or raises an exception.
        """
        pid  = project["id"]
        name = project["path_with_namespace"]

        # ── Check if analysis branch already exists ───────────────────
        if self.gl.branch_exists(pid, self.branch):
            logger.warning("⏭️   Branch '%s' already exists — skipping %s", self.branch, name)
            return "skipped"

        logger.info("🔍  Analyzing: %s", name)
        default_branch = self.gl.get_default_branch(pid)

        # ── Run all features ──────────────────────────────────────────
        files: dict[str, str] = {}

        logger.info("  [1/5]  📝  Commit Message Improver …")
        try:
            files["commit_suggestions.md"] = self.commit_improver.run(pid, default_branch)
        except Exception as exc:
            logger.error("    ❌ commit_improver failed: %s", exc)
            files["commit_suggestions.md"] = f"# Commit Suggestions\n\n> Error: {exc}\n"

        logger.info("  [2/5]  🏷️   Smart Repo Tagging …")
        try:
            tag_result = self.repo_tagger.run(pid, default_branch, project)
            files["repo_tags.md"] = tag_result["markdown"]
            if not self.dry_run and tag_result["topics"]:
                self.gl.set_project_topics(pid, tag_result["topics"])
                logger.info("    ✅  Applied %d topics to GitLab project.", len(tag_result["topics"]))
        except Exception as exc:
            logger.error("    ❌ repo_tagger failed: %s", exc)
            files["repo_tags.md"] = f"# Repo Tags\n\n> Error: {exc}\n"

        logger.info("  [3/5]  📅  Daily AI Summary …")
        try:
            files["daily_summary.md"] = self.daily_summary.run(pid, default_branch)
        except Exception as exc:
            logger.error("    ❌ daily_summary failed: %s", exc)
            files["daily_summary.md"] = f"# Daily Summary\n\n> Error: {exc}\n"

        logger.info("  [4/5]  🔀  Smart PR Summary …")
        try:
            files["pr_summaries.md"] = self.pr_summary.run(pid)
        except Exception as exc:
            logger.error("    ❌ pr_summary failed: %s", exc)
            files["pr_summaries.md"] = f"# PR Summaries\n\n> Error: {exc}\n"

        logger.info("  [5/5]  📋  Release Notes Generator …")
        try:
            files["release_notes.md"] = self.release_notes_gen.run(pid, default_branch)
        except Exception as exc:
            logger.error("    ❌ release_notes failed: %s", exc)
            files["release_notes.md"] = f"# Release Notes\n\n> Error: {exc}\n"

        # ── Commit all files ──────────────────────────────────────────
        if self.dry_run:
            logger.info("  🔍  DRY RUN — skipping commit for %s", name)
            for fname, content in files.items():
                logger.info("    Would commit: .analysis/%s (%d chars)", fname, len(content))
            return "success"

        # Create branch from default
        logger.info("  📌  Creating branch '%s' from '%s' …", self.branch, default_branch)
        try:
            self.gl.create_branch(pid, self.branch, default_branch)
        except Exception as exc:
            logger.error("  ❌ Failed to create branch '%s': %s", self.branch, exc)
            raise

        # Commit each file
        for fname, content in files.items():
            file_path = f".analysis/{fname}"
            logger.info("    💾  Committing %s …", file_path)
            try:
                self.gl.create_or_update_file(
                    project_id=pid,
                    file_path=file_path,
                    content=content,
                    branch=self.branch,
                    commit_message=f"{_COMMIT_MESSAGE}: {fname}",
                )
            except Exception as exc:
                logger.error("    ❌ Failed to commit %s: %s", file_path, exc)
                raise

        logger.info("  ✅  All files committed to branch '%s'.", self.branch)
        return "success"
