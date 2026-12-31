"""Prepare bounded candidate samples and validate model selections."""

import json
import os
import re
from itertools import islice

from .model_client import ModelHTTPError, ModelResponseError, chat
from .prompts import SYSTEM_PROMPT, response_schema


def resolve_database_id(candidates, source_database=None, source_file=None):
    """Resolve a mapping of exact string column names to sample iterables.

    Returns status, selected_column, reason. Status is selected, ambiguous,
    disabled, or unavailable. Unique/non-null checks belong to the caller.
    Five values per candidate are sent, truncated to 200 characters each.
    """
    def result(status, selected=None, reason=""):
        return {"status": status, "selected_column": selected, "reason": reason}

    if not candidates:
        return result("ambiguous", reason="No candidate columns.")
    if any(not isinstance(name, str) for name in candidates):
        return result("unavailable", reason="Candidate names must be strings.")
    if len(candidates) == 1:
        return result("selected", next(iter(candidates)), "Only one candidate.")
    if os.getenv("MODEL_BACKEND", "disabled").strip().lower() == "disabled":
        return result("disabled", reason="Model selection is disabled.")
    try:
        context = {
            "source_database": str(source_database or "")[:500],
            "source_file": str(source_file or "")[:500],
            "candidates": [
                {"column": name, "sample_values": [str(v)[:200] for v in islice(values, 5)]}
                for name, values in candidates.items()
            ],
        }
        messages = [{"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": json.dumps(context)}]
        content = chat(messages, response_schema(candidates)).strip()
        # Accept one complete JSON code block, never extract JSON from prose.
        fenced = re.fullmatch(r"```(?:json)?\s*\n(.*?)\n\s*```", content, flags=re.DOTALL | re.IGNORECASE)
        if fenced:
            content = fenced.group(1).strip()
        answer = json.loads(content)
        if not isinstance(answer, dict) or set(answer) != {"selected_column", "reason"}:
            raise ValueError("Invalid response schema")
        selected = answer["selected_column"]
        if selected is not None and (not isinstance(selected, str) or selected not in candidates):
            raise ValueError("Model selected an unknown column")
        if not isinstance(answer["reason"], str):
            raise ValueError("Invalid reason")
        return result("selected" if selected is not None else "ambiguous", selected, answer["reason"][:1000])
    except (ModelHTTPError, ModelResponseError) as exc:
        return result("unavailable", reason=str(exc))
    except json.JSONDecodeError:
        return result("unavailable", reason="Model answer was not valid JSON; selection was not accepted.")
    except Exception as exc:
        # Exceptions may contain credentials or response data; expose type only.
        return result("unavailable", reason="Model selection failed ({}).".format(type(exc).__name__))
