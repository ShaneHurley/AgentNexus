"""Immutable original intent with explicit versioned steering."""
from __future__ import annotations

import uuid
from .contracts import validate
from .util import digest


def brief(project_id, objective, criteria, *, request_type="change", constraints=(), exclusions=(), unknowns=()):
    value = {"schema": "task-brief/v1", "task_id": str(uuid.uuid4()), "project_id": project_id,
             "original_request": objective, "original_request_hash": digest(objective.encode()),
             "interpretation": objective, "criteria": criteria, "request_type": request_type,
             "constraints": list(constraints), "exclusions": list(exclusions), "critical_unknowns": list(unknowns), "steering_version": 0}
    return validate(value)


def steer(current, interpretation, criteria):
    value = {**current, "interpretation": interpretation, "criteria": criteria, "steering_version": current["steering_version"] + 1}
    return validate(value)
