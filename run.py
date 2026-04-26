"""
run.py — Entry point for the Analysis Agent.
Run with: python run.py
"""

import sys
import os

# Add project root to path so `src.*` imports work
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from src.config import load_config
from src.gitlab_client import GitLabClient
from src.llm_client import LLMClient
from src.analyzer import AnalysisAgent
from src.logger import get_logger

logger = get_logger("main")


def main():
    print("\n" + "=" * 65)
    print("        🤖  ANALYSIS AGENT  —  GitLab Repository Analyzer")
    print("=" * 65 + "\n")

    # ── 1. Load config (prompts for LLM key if missing) ──────────────
    config = load_config()

    # ── 2. Connect to GitLab ──────────────────────────────────────────
    logger.info("Connecting to GitLab at %s …", config["gitlab_url"])
    gl = GitLabClient(config["gitlab_url"], config["gitlab_token"])

    try:
        user = gl.get_current_user()
        logger.info("✅  Authenticated as: %s", user.get("name", "unknown"))
    except Exception as exc:
        logger.error("❌  GitLab authentication failed: %s", exc)
        sys.exit(1)

    # ── 3. Fetch projects ─────────────────────────────────────────────
    group = config.get("gitlab_group", "").strip()
    logger.info("Fetching projects%s …", f" in group '{group}'" if group else "")
    projects = gl.get_projects(group=group or None)

    if not projects:
        logger.warning("No projects found. Check your token permissions or GITLAB_GROUP.")
        sys.exit(0)

    logger.info("Found %d project(s).\n", len(projects))

    # ── 4. Init LLM client ────────────────────────────────────────────
    llm = LLMClient(
        provider=config["llm_provider"],
        api_key=config["llm_api_key"],
        model=config["llm_model"],
    )

    # ── 5. Run agent on each project ──────────────────────────────────
    agent = AnalysisAgent(
        gl_client=gl,
        llm_client=llm,
        branch=config.get("analysis_branch", "auto-analysis"),
        dry_run=config.get("dry_run", False),
    )

    results = {"skipped": [], "success": [], "failed": []}

    for idx, project in enumerate(projects, 1):
        pid  = project["id"]
        name = project["path_with_namespace"]
        print(f"\n{'─'*65}")
        print(f"  [{idx}/{len(projects)}]  📁  {name}  (ID: {pid})")
        print(f"{'─'*65}")

        try:
            status = agent.run(project)
            results[status].append(name)
        except Exception as exc:
            logger.error("Unexpected error on %s: %s", name, exc, exc_info=True)
            results["failed"].append(name)

    # ── 6. Final summary ──────────────────────────────────────────────
    print("\n" + "=" * 65)
    print("  📊  FINAL SUMMARY")
    print("=" * 65)
    print(f"  ✅  Success  : {len(results['success'])}")
    print(f"  ⏭️   Skipped  : {len(results['skipped'])}")
    print(f"  ❌  Failed   : {len(results['failed'])}")

    if results["success"]:
        print("\n  Processed repos:")
        for r in results["success"]:
            print(f"    ✅  {r}")

    if results["skipped"]:
        print("\n  Skipped (branch already exists):")
        for r in results["skipped"]:
            print(f"    ⏭️   {r}")

    if results["failed"]:
        print("\n  Failed repos:")
        for r in results["failed"]:
            print(f"    ❌  {r}")

    print("=" * 65 + "\n")


if __name__ == "__main__":
    main()
