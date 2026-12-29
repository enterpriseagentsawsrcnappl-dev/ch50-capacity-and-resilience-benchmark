"""Model adapter for the test-driver agent's report. It writes prose from measured facts only.

OfflineWriter is deterministic and used for tests and the demo. BedrockWriter calls Amazon Bedrock through the
Converse API when BENCH_MODEL_PROVIDER=bedrock. The model under test is never called by this adapter.
"""

from __future__ import annotations

from typing import Protocol

from app.config import Settings


class ReportWriter(Protocol):
    name: str

    def write(self, facts: list[str]) -> str: ...


class OfflineWriter:
    name = "offline-report-v1"

    def write(self, facts: list[str]) -> str:
        return "\n".join(f"- {f}" for f in facts)


class BedrockWriter:
    """Writes the report with a Bedrock model. Needs AWS credentials; not used in tests."""

    name = "bedrock"

    def __init__(self, settings: Settings) -> None:
        import boto3

        self._client = boto3.client("bedrock-runtime", region_name=settings.aws_region)
        self._model_id = settings.bedrock_model_id

    def write(self, facts: list[str]) -> str:
        resp = self._client.converse(
            modelId=self._model_id,
            messages=[{"role": "user", "content": [{"text": "Write a short capacity report from these measured facts only:\n- " + "\n- ".join(facts)}]}],
            inferenceConfig={"maxTokens": 400, "temperature": 0},
        )
        return resp["output"]["message"]["content"][0]["text"].strip()


def build_writer(settings: Settings) -> ReportWriter:
    return BedrockWriter(settings) if settings.model_provider == "bedrock" else OfflineWriter()
