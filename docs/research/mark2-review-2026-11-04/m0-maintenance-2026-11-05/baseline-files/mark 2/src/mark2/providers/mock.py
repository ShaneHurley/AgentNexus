"""Deterministic simulation provider; never a live qualification source."""
from __future__ import annotations

from .base import InvocationResult, Provider, TokenUsage


class MockProvider(Provider):
    name = "mock"
    simulated = True

    def __init__(self, responses):
        self.responses = iter(responses)

    def invoke(self, request):
        return InvocationResult(output=next(self.responses), model="mock", usage=TokenUsage(evidence_status="unknown"))
