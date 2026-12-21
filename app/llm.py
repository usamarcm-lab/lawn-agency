"""Thin wrapper around the Anthropic SDK: structured JSON output, optional web search,
pause_turn handling, refusal fallbacks and token accounting."""
import json
from dataclasses import dataclass

import anthropic

from app.config import CLAUDE_MODEL

def web_search_tool(max_uses: int) -> dict:
    # Each search costs $10 per 1,000 plus tokens; keep it small to stay cheap.
    return {"type": "web_search_20260318", "name": "web_search", "max_uses": max_uses,
            "user_location": {"type": "approximate", "country": "PK", "timezone": "Asia/Karachi"}}


# Server-side refusal fallbacks exist for Opus/Sonnet/Fable only; Haiku 5.5 rejects a fallback list.
FALLBACK_MODELS = ("claude-opus-5-5", "claude-opus-5", "claude-sonnet-5-5", "claude-fable-5-2", "claude-fable-5-1")


@dataclass
class LLMResult:
    data: dict
    input_tokens: int
    output_tokens: int
    sources: list


def call_json(system: str, prompt: str, schema: dict, *, web_search: bool = False, max_searches: int = 5,
              effort: str = "medium", client: anthropic.Anthropic | None = None) -> LLMResult:
    client = client or anthropic.Anthropic()  # reads ANTHROPIC_API_KEY from env
    messages = [{"role": "user", "content": prompt}]
    kwargs = dict(
        model=CLAUDE_MODEL, max_tokens=32000, system=system,
        output_config={"effort": effort, "format": {"type": "json_schema", "schema": schema}},
    )
    if CLAUDE_MODEL in FALLBACK_MODELS:
        kwargs |= dict(betas=["server-side-fallback-2026-07-01"], fallbacks="default")
    if web_search:
        kwargs["tools"] = [web_search_tool(max_searches)]

    in_tok = out_tok = 0
    sources: list[str] = []
    api = client.beta.messages if "betas" in kwargs else client.messages
    with api.stream(messages=messages, **kwargs) as stream:
        resp = stream.get_final_message()
    for _ in range(5):
        in_tok += resp.usage.input_tokens
        out_tok += resp.usage.output_tokens
        for block in resp.content:
            if block.type == "web_search_tool_result" and isinstance(block.content, list):
                sources += [r.url for r in block.content if getattr(r, "url", None)]
        if resp.stop_reason != "pause_turn":
            break
        messages.append({"role": "assistant", "content": resp.content})
        with api.stream(messages=messages, **kwargs) as stream:
            resp = stream.get_final_message()

    if resp.stop_reason == "refusal":
        raise RuntimeError(f"Model declined the request: {getattr(resp, 'stop_details', None)}")
    if resp.stop_reason == "max_tokens":
        raise RuntimeError("Output hit max_tokens before the JSON finished")
    text = next(b.text for b in reversed(resp.content) if b.type == "text")
    return LLMResult(json.loads(text), in_tok, out_tok, sorted(set(sources)))
