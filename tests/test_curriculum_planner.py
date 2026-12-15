import asyncio
import json

import pytest
from pydantic import ValidationError

from models.curriculum import CurriculumPlan
from models.diagnostic import DiagnosticResult
from models.student_profile import StudentProfile
from services.curriculum_planning import (
    CurriculumPlannerService,
)
from services.structured_llm import ModelResponseError
from test_student_profile import valid_profile_data


def profile():
    return StudentProfile.model_validate(valid_profile_data())


def diagnostic():
    return DiagnosticResult.model_validate(
        {
            "score_percentage": 50,
            "questions_answered": 2,
            "identified_knowledge_gaps": ["carbon fixation"],
            "concepts_understood": ["light absorption"],
            "answers": [],
        }
    )


def recommendations_payload():
    return {
        "recommended_strategy": "Use a labeled diagram and worked examples.",
        "planned_learning_steps": [
            {
                "title": "Review the Calvin cycle",
                "description": "Trace how carbon dioxide becomes sugar.",
                "concept": "carbon fixation",
            }
        ],
        "next_planned_action": "Explain the Calvin cycle in your own words.",
    }


def test_curriculum_plan_generation_and_structured_validation(monkeypatch):
    captured = {}

    async def fake_request_json(system_prompt, user_prompt):
        captured["system"] = system_prompt
        captured["user"] = json.loads(user_prompt)
        return {
            "student_profile": {"student_id": "ignored-model-copy"},
            "diagnostic_result": {"score_percentage": 2},
            "curriculum_plan": recommendations_payload(),
        }

    monkeypatch.setattr(
        "services.curriculum_planning.request_json",
        fake_request_json,
    )
    result = asyncio.run(
        CurriculumPlannerService().generate_plan(profile(), diagnostic())
    )

    assert isinstance(result, CurriculumPlan)
    assert result.student_id == "student-123"
    assert result.diagnostic_score == 50
    assert result.planned_learning_steps[0].concept == "carbon fixation"
    assert captured["user"]["student_profile"]["student_id"] == "student-123"
    assert captured["user"]["diagnostic_result"]["score_percentage"] == 50


def test_planner_normalizes_structured_next_action(monkeypatch):
    async def fake_request_json(_system_prompt, _user_prompt):
        return {
            "curriculum_plan": {
                **recommendations_payload(),
                "next_planned_action": {
                    "title": "Review and Reflect",
                    "description": "Revisit the chlorophyll diagram.",
                },
            }
        }

    monkeypatch.setattr(
        "services.curriculum_planning.request_json",
        fake_request_json,
    )
    result = asyncio.run(
        CurriculumPlannerService().generate_plan(profile(), diagnostic())
    )
    assert result.next_planned_action == (
        "Review and Reflect: Revisit the chlorophyll diagram."
    )


@pytest.mark.parametrize(
    "change",
    [
        {"recommended_strategy": ""},
        {"planned_learning_steps": []},
        {"next_planned_action": ""},
        {"unexpected_field": "not allowed"},
    ],
)
def test_planner_rejects_invalid_or_inconsistent_output(monkeypatch, change):
    async def fake_request_json(_system_prompt, _user_prompt):
        return {"curriculum_plan": {**recommendations_payload(), **change}}

    monkeypatch.setattr(
        "services.curriculum_planning.request_json",
        fake_request_json,
    )

    with pytest.raises(ModelResponseError):
        asyncio.run(CurriculumPlannerService().generate_plan(profile(), diagnostic()))


def test_curriculum_schema_rejects_mastery_outside_range():
    with pytest.raises(ValidationError):
        CurriculumPlan.model_validate(
            {
                "student_id": "student-123",
                "course_name": "Biology",
                "grade": "Grade 10",
                "current_topic": "Photosynthesis",
                "learning_objective": "Explain how plants convert light into chemical energy.",
                "diagnostic_score": 50,
                "identified_knowledge_gaps": ["carbon fixation"],
                "concepts_understood": ["light absorption"],
                "target_mastery": 101,
                **recommendations_payload(),
            }
        )
