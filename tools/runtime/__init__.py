"""Shared isolated model runner and Methuselah engine bridge for tools/play.py and tools/leaktest."""

from tools.runtime.bridge import (
    ALLOWED_SUBCOMMANDS,
    FORBIDDEN_TOKENS,
    CommandRejectedError,
    EngineBridge,
    extract_engine_surface,
    extract_legitimate_disclosures,
)
from tools.runtime.models import (
    AGY_BIN,
    AGY_DENY_SETTINGS,
    AGY_EMPTY_DIR,
    GROK_BIN,
    GROK_DISALLOWED_TOOLS,
    GROK_EMPTY_DIR,
    SCRATCH_ROOT,
    ModelResponse,
    call_agy,
    call_grok,
    ensure_isolated_dirs,
    extract_json_object,
    prove_isolation,
)

__all__ = [
    "ALLOWED_SUBCOMMANDS",
    "FORBIDDEN_TOKENS",
    "CommandRejectedError",
    "EngineBridge",
    "extract_legitimate_disclosures",
    "AGY_BIN",
    "AGY_DENY_SETTINGS",
    "AGY_EMPTY_DIR",
    "GROK_BIN",
    "GROK_DISALLOWED_TOOLS",
    "GROK_EMPTY_DIR",
    "SCRATCH_ROOT",
    "ModelResponse",
    "call_agy",
    "call_grok",
    "ensure_isolated_dirs",
    "extract_json_object",
    "prove_isolation",
]
