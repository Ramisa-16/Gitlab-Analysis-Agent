"""
config.py — Load and validate all configuration.
Prompts the user to choose an LLM provider and enter an API key
if none is present, then persists the choice back to .env.
"""

import os
import sys
from pathlib import Path
from dotenv import load_dotenv, set_key

ENV_PATH = Path(__file__).resolve().parent.parent / ".env"

PROVIDERS = {
    "1": ("anthropic", "ANTHROPIC_API_KEY", "ANTHROPIC_MODEL", "claude-haiku-4-5"),
    "2": ("openai",    "OPENAI_API_KEY",    "OPENAI_MODEL",    "gpt-4o-mini"),
    "3": ("gemini",    "GEMINI_API_KEY",    "GEMINI_MODEL",    "gemini-2.5-flash"),
}


def _prompt_llm_setup() -> tuple[str, str, str]:
    """Interactively ask the user which LLM to use and get the API key."""
    print("\n┌─────────────────────────────────────────────┐")
    print("│   No LLM provider configured.               │")
    print("│   Please choose one:                        │")
    print("│                                             │")
    print("│   1) Anthropic  (Claude)                    │")
    print("│   2) OpenAI     (GPT)                       │")
    print("│   3) Gemini     (Google)                    │")
    print("└─────────────────────────────────────────────┘")

    while True:
        choice = input("  Enter choice [1/2/3]: ").strip()
        if choice in PROVIDERS:
            break
        print("  ⚠️  Invalid choice. Enter 1, 2, or 3.")

    provider, env_key, env_model, default_model = PROVIDERS[choice]

    print(f"\n  You chose: {provider.upper()}")
    api_key = input(f"  Enter your {provider.upper()} API key: ").strip()
    while not api_key:
        api_key = input("  API key cannot be empty. Try again: ").strip()

    model = input(f"  Model name [{default_model}]: ").strip() or default_model

    # Persist to .env
    ENV_PATH.touch(exist_ok=True)
    set_key(str(ENV_PATH), "LLM_PROVIDER", provider)
    set_key(str(ENV_PATH), "LLM_API_KEY",  api_key)
    set_key(str(ENV_PATH), "LLM_MODEL",    model)
    # Also set the provider-specific key so existing code still works
    set_key(str(ENV_PATH), env_key,   api_key)
    set_key(str(ENV_PATH), env_model, model)

    print(f"  ✅  Saved to .env — provider={provider}, model={model}\n")
    return provider, api_key, model


def load_config() -> dict:
    """Return a fully-resolved configuration dictionary."""
    load_dotenv(dotenv_path=ENV_PATH, override=True)

    # ── GitLab ────────────────────────────────────────────────────────
    gitlab_url   = os.getenv("GITLAB_URL", "").strip()
    gitlab_token = os.getenv("GITLAB_TOKEN", "").strip()

    if not gitlab_url:
        print("❌  GITLAB_URL is not set in .env")
        sys.exit(1)
    if not gitlab_token:
        print("❌  GITLAB_TOKEN is not set in .env")
        sys.exit(1)

    # ── LLM ───────────────────────────────────────────────────────────
    provider = os.getenv("LLM_PROVIDER", "").strip()
    api_key  = os.getenv("LLM_API_KEY",  "").strip()
    model    = os.getenv("LLM_MODEL",    "").strip()

    # Fall back to provider-specific env vars
    if not api_key:
        if os.getenv("ANTHROPIC_API_KEY"):
            provider = "anthropic"
            api_key  = os.getenv("ANTHROPIC_API_KEY", "")
            model    = os.getenv("ANTHROPIC_MODEL", "claude-haiku-4-5")
        elif os.getenv("OPENAI_API_KEY"):
            provider = "openai"
            api_key  = os.getenv("OPENAI_API_KEY", "")
            model    = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
        elif os.getenv("GEMINI_API_KEY"):
            provider = "gemini"
            api_key  = os.getenv("GEMINI_API_KEY", "")
            model    = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")

    if not api_key:
        provider, api_key, model = _prompt_llm_setup()

    dry_run_raw = os.getenv("DRY_RUN", "0").strip()
    dry_run = dry_run_raw in ("1", "true", "yes")

    return {
        "gitlab_url":      gitlab_url,
        "gitlab_token":    gitlab_token,
        "gitlab_group":    os.getenv("GITLAB_GROUP", "").strip(),
        "llm_provider":    provider,
        "llm_api_key":     api_key,
        "llm_model":       model,
        "analysis_branch": os.getenv("ANALYSIS_BRANCH", "auto-analysis").strip(),
        "dry_run":         dry_run,
    }
