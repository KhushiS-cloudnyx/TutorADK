import asyncio
from types import SimpleNamespace

import pytest

from models.diagnostic import (
    DiagnosticAnswer,
    DiagnosticQuestion,
    DiagnosticResult,
)
from models.curriculum import CurriculumPlan
from models.student_profile import StudentProfile
from services.diagnostic_assessment import (
    DiagnosticAssessmentService,
)
from services.learning_state import (
    DIAGNOSTIC_INDEX_STATE_KEY,
    DIAGNOSTIC_RESULT_STATE_KEY,
    LEARNING_STATUS_STATE_KEY,
    PROFILE_STATE_KEY,
    LearningStateService,
)
from services.student_workflow import (
    save_student_profile,
    start_diagnostic,
    submit_diagnostic_answer,
)


class FakeToolContext:
    def __init__(self):
        self.user_id = "student-123"
        self.state = {}


def test_diagnostic_workflow_persists_each_turn_and_completes(monkeypatch):
    context = FakeToolContext()
    save_student_profile(
        student_name="Maya",
        course_name="Biology",
        grade="Grade 10",
        current_topic="Photosynthesis",
        learning_objective="Explain how plants use light.",
        tool_context=context,
    )
    questions = [
        DiagnosticQuestion(
            question="What absorbs light?",
            concept="light absorption",
            expected_answer="Chlorophyll.",
            rubric="Identify chlorophyll.",
        ),
        DiagnosticQuestion(
            question="Where does carbon fixation occur?",
            concept="carbon fixation",
            expected_answer="In the Calvin cycle.",
            rubric="Identify the Calvin cycle.",
        ),
    ]

    async def fake_generate_questions(self, _profile):
        return questions

    evaluations = iter(
        [
            DiagnosticAnswer(
                question=questions[0].question,
                concept=questions[0].concept,
                answer="Chlorophyll",
                awarded_points=1,
                feedback="Correct.",
            ),
            DiagnosticAnswer(
                question=questions[1].question,
                concept=questions[1].concept,
                answer="I don't know",
                awarded_points=0,
                feedback="Review the Calvin cycle.",
            ),
        ]
    )

    async def fake_assess_answer(self, _profile, _question, _answer):
        return next(evaluations)

    monkeypatch.setattr(
        DiagnosticAssessmentService, "generate_questions", fake_generate_questions
    )
    monkeypatch.setattr(
        DiagnosticAssessmentService, "assess_answer", fake_assess_answer
    )

    first_question = asyncio.run(start_diagnostic(context))
    first_result = asyncio.run(
        submit_diagnostic_answer("Chlorophyll", context)
    )
    completed = asyncio.run(submit_diagnostic_answer("I don't know", context))

    assert first_question["question"] == questions[0].question
    assert "expected_answer" not in first_question
    assert first_result["question"] == questions[1].question
    assert completed["score_percentage"] == 50
    assert completed["identified_knowledge_gaps"] == ["carbon fixation"]
    assert context.state[DIAGNOSTIC_INDEX_STATE_KEY] == 2
    assert context.state[LEARNING_STATUS_STATE_KEY] == "diagnostic_complete"
    assert context.state[DIAGNOSTIC_RESULT_STATE_KEY]["score_percentage"] == 50
    assert context.state[PROFILE_STATE_KEY]["student_id"] == "student-123"


def test_state_service_requires_profile_and_diagnostic_before_planning():
    context = SimpleNamespace(state={})

    with pytest.raises(ValueError, match="Save the student profile"):
        LearningStateService.get_profile(context)

    context.state[PROFILE_STATE_KEY] = StudentProfile(
        student_id="student-123",
        student_name="Maya",
        course_name="Biology",
        grade="Grade 10",
        current_topic="Photosynthesis",
        learning_objective="Explain photosynthesis.",
    ).model_dump(mode="json")
    with pytest.raises(ValueError, match="Complete the diagnostic"):
        LearningStateService.get_diagnostic_result(context)


def test_diagnostic_result_from_empty_answers_is_rejected():
    with pytest.raises(ValueError, match="at least one answer"):
        DiagnosticResult.from_answers([])


def test_student_profile_is_required_before_starting_a_diagnostic():
    with pytest.raises(ValueError, match="Save the student profile"):
        asyncio.run(start_diagnostic(FakeToolContext()))


def test_learning_plan_updates_session_status_and_mastery():
    context = FakeToolContext()
    profile = StudentProfile(
        student_id=context.user_id,
        student_name="Maya",
        course_name="Biology",
        grade="Grade 10",
        current_topic="Photosynthesis",
        learning_objective="Explain photosynthesis.",
        target_mastery=90,
    )
    LearningStateService.save_profile(profile, context)
    LearningStateService.complete_diagnostic(
        DiagnosticResult(
            score_percentage=50,
            questions_answered=1,
            identified_knowledge_gaps=["carbon fixation"],
            concepts_understood=["light absorption"],
            answers=[
                DiagnosticAnswer(
                    question="Question",
                    concept="light absorption",
                    answer="Answer",
                    awarded_points=0.5,
                    feedback="Partial.",
                )
            ],
        ),
        context,
    )
    plan = CurriculumPlan(
        student_id=profile.student_id,
        course_name=profile.course_name,
        grade=profile.grade,
        current_topic=profile.current_topic,
        learning_objective=profile.learning_objective,
        diagnostic_score=50,
        identified_knowledge_gaps=["carbon fixation"],
        concepts_understood=["light absorption"],
        target_mastery=90,
        recommended_strategy="Use diagrams and examples.",
        planned_learning_steps=[
            {
                "title": "Review the Calvin cycle",
                "description": "Trace carbon fixation.",
                "concept": "carbon fixation",
            }
        ],
        next_planned_action="Explain the Calvin cycle.",
    )

    LearningStateService.save_learning_plan(plan, context)

    assert context.state[LEARNING_STATUS_STATE_KEY] == "plan_ready"
    assert context.state["current_topic"] == "Photosynthesis"
    assert context.state["target_mastery"] == 90
    assert context.state["learning_plan"]["student_id"] == context.user_id
