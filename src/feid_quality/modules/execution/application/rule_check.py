"""Checks against an answer that was already received (AI-5): the same engine that runs a request's rules, applied to
the status, headers and body of an answer kept somewhere, to know whether a rule would hold on it."""
from __future__ import annotations

from ..domain.evaluation import check_assertions
from ..domain.http import Headers, HttpResponse


def check_rules(http_status: int, headers: dict, body: str, duration_ms: float, rules: list[dict]) -> list[dict]:
    """One {rule, passed, actual} per rule, as the engine evaluates them on a real answer."""
    response = HttpResponse(status_code=http_status, headers=Headers(dict(headers or {})), text=body or '',
                            elapsed_ms=float(duration_ms or 0))
    return check_assertions(response, rules, response.elapsed_ms)
