import asyncio
import json

import pytest

from models.diagnostic import (
    DiagnosticAnswer,
    DiagnosticQuestion,
    DiagnosticResult,
)
from models.student_profile import StudentProfile
from services.diagnostic_assessment import (
    DiagnosticAssessmentService,
    build_diagnostic_result,
)
from services.structured_llm import ModelResponseError
from test_student_profile import valid_profile_data


def profile():
    return StudentProfile.model_validate(valid_profile_data())


def question(concept="light reactions"):
    return DiagnosticQuestion(
        question="What role does chlorophyll play in photosynthesis?",
        concept=concept,
        expected_answer="Chlorophyll absorbs light energy.",
        rubric="Award full credit for identifying light absorption.",
    )


def test_question_generation_is_topic_specific_and_validated(monkeypatch):
    captured = {}

    async def fake_request_json(system_prompt, user_prompt):
        captured["system"] = system_prompt
        captured["user"] = json.loads(user_prompt)
        return {
            "questions": [
                {
                    "question": "What does chlorophyll absorb?",
                    "concept": "light absorption",
                    "expected_answer": "Light energy.",
                    "rubric": "Full credit identifies light energy.",
                },
                {
                    "question": "Where does photosynthesis occur?",
                    "concept": "chloroplasts",
                    "expected_answer": "Chloroplasts.",
                    "rubric": "Full credit identifies chloroplasts.",
                },
            ]
        }

    monkeypatch.setattr(
        "services.diagnostic_assessment.request_json",
        fake_request_json,
    )
    questions = asyncio.run(
        DiagnosticAssessmentService().generate_questions(profile(), question_count=2)
    )

    assert len(questions) == 2
    assert captured["user"]["topic"] == "Photosynthesis"
    assert captured["user"]["grade"] == "Grade 10"


def test_question_generation_rejects_invalid_or_wrong_count(monkeypatch):
    async def fake_request_json(_system_prompt, _user_prompt):
        return {"questions": [{"question": "Short", "concept": "", "oops": True}]}

    monkeypatch.setattr(
        "services.diagnostic_assessment.request_json",
        fake_request_json,
    )

    with pytest.raises(ModelResponseError, match="invalid diagnostic questions"):
        asyncio.run(DiagnosticAssessmentService().generate_questions(profile()))

    async def wrong_count(_system_prompt, _user_prompt):
        return {
            "questions": [
                {
                    "question": "What absorbs light?",
                    "concept": "light absorption",
                    "expected_answer": "Chlorophyll",
                    "rubric": "Identify chlorophyll",
                }
            ]
        }

    monkeypatch.setattr(
        "services.diagnostic_assessment.request_json",
        wrong_count,
    )
    with pytest.raises(ModelResponseError, match="Expected at least 3"):
        asyncio.run(DiagnosticAssessmentService().generate_questions(profile()))


def test_question_generation_trims_excess_model_questions(monkeypatch):
    question_data = {
        "question": "What absorbs light?",
        "concept": "light absorption",
        "expected_answer": "Chlorophyll.",
        "rubric": "Identify chlorophyll.",
    }

    async def fake_request_json(_system_prompt, _user_prompt):
        return {"questions": [question_data, question_data]}

    monkeypatch.setattr(
        "services.diagnostic_assessment.request_json",
        fake_request_json,
    )

    questions = asyncio.run(
        DiagnosticAssessmentService().generate_questions(profile(), question_count=1)
    )

    assert len(questions) == 1


def test_answer_evaluation_uses_model_score_and_calculates_gaps(monkeypatch):
    evaluations = iter(
        [
            {"awarded_points": 1, "feedback": "Correctly identified light absorption."},
            {"awarded_points": 0.5, "feedback": "Partially explained carbon fixation."},
            {"awarded_points": 0, "feedback": "Review the role of glucose."},
        ]
    )

    async def fake_request_json(_system_prompt, _user_prompt):
        return next(evaluations)

    monkeypatch.setattr(
        "services.diagnostic_assessment.request_json",
        fake_request_json,
    )
    service = DiagnosticAssessmentService()
    answers = [
        asyncio.run(service.assess_answer(profile(), question(concept), "My answer"))
        for concept in ["light reactions", "carbon fixation", "glucose production"]
    ]

    result = build_diagnostic_result(answers)

    assert result.score_percentage == 50.0
    assert result.identified_knowledge_gaps == [
        "carbon fixation",
        "glucose production",
    ]
    assert result.concepts_understood == ["light reactions"]
    assert result.questions_answered == 3


def test_blank_answer_and_invalid_model_score_are_rejected(monkeypatch):
    service = DiagnosticAssessmentService()
    with pytest.raises(ValueError, match="must not be blank"):
        asyncio.run(service.evaluate_answer(profile(), question(), "  "))

    async def invalid_evaluation(_system_prompt, _user_prompt):
        return {"awarded_points": 2, "feedback": "Invalid score"}

    monkeypatch.setattr(
        "services.diagnostic_assessment.request_json",
        invalid_evaluation,
    )
    with pytest.raises(ModelResponseError, match="invalid diagnostic evaluation"):
        asyncio.run(service.evaluate_answer(profile(), question(), "Answer"))


def test_result_requires_at_least_one_answer():
    with pytest.raises(ValueError):
        DiagnosticResult.from_answers([])


def test_diagnostic_result_is_derived_from_model_evaluations():
    result = DiagnosticResult.from_answers(
        [
            DiagnosticAnswer(
                question="Question",
                concept="Concept",
                answer="Answer",
                awarded_points=0.25,
                feedback="Partially correct.",
            )
        ]
    )

    assert result.score_percentage == 25.0
