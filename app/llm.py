"""Model adapter for plain-language explanations. It describes a change; it cannot publish one.

OfflineExplainer is deterministic and used for tests and the demo. BedrockExplainer calls Amazon Bedrock through
the Converse API when POLICY_MODEL_PROVIDER=bedrock.
"""

from __future__ import annotations

from typing import Protocol

from app.config import Settings


class Explainer(Protocol):
    name: str

    def explain(self, facts: list[str]) -> str: ...


class OfflineExplainer:
    name = "offline-explainer-v1"

    def explain(self, facts: list[str]) -> str:
        return " ".join(facts) if facts else "This change does not change what the policy allows or denies."


class BedrockExplainer:
    """Explains with a Bedrock model. Needs AWS credentials; not used in tests."""

    name = "bedrock"

    def __init__(self, settings: Settings) -> None:
        import boto3

        self._client = boto3.client("bedrock-runtime", region_name=settings.aws_region)
        self._model_id = settings.bedrock_model_id

    def explain(self, facts: list[str]) -> str:
        resp = self._client.converse(
            modelId=self._model_id,
            messages=[{"role": "user", "content": [{"text": "Explain this policy change to a reviewer in plain language. Use only these facts:\n- " + "\n- ".join(facts)}]}],
            inferenceConfig={"maxTokens": 300, "temperature": 0},
        )
        return resp["output"]["message"]["content"][0]["text"].strip()


def build_explainer(settings: Settings) -> Explainer:
    return BedrockExplainer(settings) if settings.model_provider == "bedrock" else OfflineExplainer()
