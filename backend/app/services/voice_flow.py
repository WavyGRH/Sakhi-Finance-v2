"""Map a free-form spoken answer to a psychometric option key.

The applicant answers a behavioral question in natural speech ("I would rather save it"); this
turns that into the option key the scorer expects ("B"). A literal letter ("A"/"B") short-circuits
the LLM; otherwise the shared chat model picks the best-matching option, or "" when unsure (so the
UI can re-ask or fall back to tapping).
"""
from __future__ import annotations

import re

from app.services.llm import get_chat_model


def classify_answer(prompt: str, options: dict, said: str, lang: str = "en") -> str:
    said = (said or "").strip()
    keys = [str(k) for k in options.keys()]
    if not said or not keys:
        return ""

    # Fast path: the user literally said an option letter.
    m = re.search(r"\b([A-Da-d])\b", said)
    if m and m.group(1).upper() in [k.upper() for k in keys]:
        return next(k for k in keys if k.upper() == m.group(1).upper())

    model = get_chat_model()
    if model is None:
        return ""
    opts_text = "\n".join(f"{k}: {v}" for k, v in options.items())
    msg = (
        "A user answered a multiple-choice question by voice. Map their answer to exactly one "
        "option key.\n"
        f"Question: {prompt}\n"
        f"Options:\n{opts_text}\n"
        f'User said: "{said}"\n'
        f"Reply with ONLY the option key ({'/'.join(keys)}), or NONE if it does not match any option."
    )
    try:
        out = (model.invoke(msg).content or "").strip().upper()
    except Exception:
        return ""
    if "NONE" in out:
        return ""
    for k in keys:
        if k.upper() in out:
            return k
    return ""
