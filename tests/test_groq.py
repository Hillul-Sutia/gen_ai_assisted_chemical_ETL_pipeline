"""Run explicitly to test Groq access; test discovery never sends a request."""

import os
from urllib.parse import urlsplit

from mpds_cl_and_pipeline.id_resolver.model_client import ModelHTTPError, chat


def main():
    if os.getenv("MODEL_BACKEND", "").strip().lower() != "openai":
        print("Set MODEL_BACKEND=openai in .env.")
        return 1
    if urlsplit(os.getenv("MODEL_API_BASE", "").strip()).hostname != "api.groq.com":
        print("Set MODEL_API_BASE=https://api.groq.com/openai/v1 in .env.")
        return 1
    if not os.getenv("MODEL_API_KEY", "").strip():
        print("MODEL_API_KEY is missing. Set it locally in .env; do not share it.")
        return 1
    if not os.getenv("MODEL_NAME", "").strip():
        print("Set MODEL_NAME to a model available to your Groq account.")
        return 1
    print("Sending one short request to Groq (uses API quota)...", flush=True)
    try:
        chat([{"role": "user", "content": "Reply with OK."}], {})
    except ModelHTTPError as exc:
        print(str(exc))
        return 1
    except Exception as exc:
        print("Groq connection failed ({}).".format(type(exc).__name__))
        return 1
    print("Groq API connection succeeded: received a non-empty model response.")
    print("This checks API access, not ID selection accuracy.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
