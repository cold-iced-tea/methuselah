"""Compatibility re-exports from tools.runtime.bridge (single shared implementation)."""

from tools.runtime.bridge import (
    ALLOWED_SUBCOMMANDS,
    FORBIDDEN_TOKENS,
    REPO_ROOT,
    CommandRejectedError,
    EngineBridge,
    extract_engine_surface,
    extract_legitimate_disclosures,
)

__all__ = [
    "ALLOWED_SUBCOMMANDS",
    "FORBIDDEN_TOKENS",
    "REPO_ROOT",
    "CommandRejectedError",
    "EngineBridge",
    "extract_engine_surface",
    "extract_legitimate_disclosures",
]
