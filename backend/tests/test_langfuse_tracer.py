"""
What this file does: Tests Langfuse trace/span recording and prompt versioning (`9.1` & `9.2`).
Where data comes from: In-memory `ClaimTraceRecorder` and a stubbed Langfuse client.
What we do: Verifies child spans, prompt version fallback, and Langfuse forwarding without network calls.
What we pass next: Reports pass/fail results via `pytest` offline.
"""

from typing import Any

from app.services.observability.langfuse_tracer import (
    CLAIM_EXTRACTION_PROMPT_V1,
    ClaimTraceRecorder,
    PromptVersion,
    resolve_prompt_version,
)


class _FakeLangfuseTrace:
    def __init__(self) -> None:
        self.recorded_spans: list[dict[str, Any]] = []

    def span(self, *, name: str, metadata: dict[str, Any]) -> None:
        self.recorded_spans.append({"name": name, "metadata": metadata})


class _FakeLangfuseClient:
    def __init__(self) -> None:
        self.trace_obj = _FakeLangfuseTrace()
        self.flushed = False

    def trace(self, *, name: str, metadata: dict[str, Any]) -> _FakeLangfuseTrace:
        return self.trace_obj

    def get_prompt(self, name: str) -> Any:
        return type("_RemotePrompt", (), {"prompt": "Remote prompt v2", "version": 2})()

    def flush(self) -> None:
        self.flushed = True


def test_claim_trace_recorder_records_spans_and_flushes_to_langfuse() -> None:
    fake_client = _FakeLangfuseClient()
    tracer = ClaimTraceRecorder(langfuse_client=fake_client)

    with tracer.span("model_router", model_name="gpt-4o-mini") as meta:
        meta["tier"] = "fast_small"

    with tracer.span(
        "llm_extraction",
        prompt=CLAIM_EXTRACTION_PROMPT_V1,
        model_name="gpt-4o-mini",
    ) as meta:
        meta["claim_id"] = "CLM-100"

    tracer.flush()

    assert len(tracer.spans) == 2
    assert tracer.spans[0].step_name == "model_router"
    assert tracer.spans[1].prompt_version == "v1"
    assert len(fake_client.trace_obj.recorded_spans) == 2
    assert fake_client.flushed is True


def test_resolve_prompt_version_falls_back_to_local_when_offline() -> None:
    local = PromptVersion(name="claim-bill-extractor", version="v1", template="Local")
    resolved_offline = resolve_prompt_version(local, langfuse_client=None)
    assert resolved_offline == local

    resolved_remote = resolve_prompt_version(local, langfuse_client=_FakeLangfuseClient())
    assert resolved_remote.version == "langfuse-v2"
    assert resolved_remote.template == "Remote prompt v2"
