"""Shared LLM access for Sakhi (statement parser + AI loan officer).

One place to build the LangChain chat model from the provider config, so the parser and
the loan officer cannot drift on provider/model. Returns None when the LLM is disabled,
the provider package is missing, or init fails, so callers degrade (parser) or fail fast
(officer) instead of hanging.
"""
from __future__ import annotations

import logging

from app.config import LLM_MODEL, LLM_PARSER_ENABLED, LLM_PROVIDER

logger = logging.getLogger("sakhi.llm")

_model = None
_ready = False


def get_chat_model():
    """Return the cached base chat model, or None if the LLM is unavailable."""
    global _model, _ready
    if _ready:
        return _model
    _ready = True
    if not LLM_PARSER_ENABLED:
        logger.info("LLM disabled (LLM_PARSER_ENABLED=false).")
        return None
    try:
        from langchain.chat_models import init_chat_model

        # Default token cap: the loan officer's replies are short, and a large max_tokens
        # would be counted against Groq's free-tier per-minute token limit (413 errors).
        _model = init_chat_model(LLM_MODEL, model_provider=LLM_PROVIDER)
        logger.info("LLM ready: provider=%s model=%s", LLM_PROVIDER, LLM_MODEL)
    except Exception as e:  # missing provider package, missing key, bad config
        logger.warning("LLM unavailable (%s).", e)
        _model = None
    return _model
