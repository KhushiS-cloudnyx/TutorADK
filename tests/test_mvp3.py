import asyncio
from types import SimpleNamespace

import pytest

from google.adk.agents import LoopAgent

from config.learning_config import (
    MasteryStatus,
    TeachingStrategy,
)
from models.curriculum import CurriculumPlan
from models.quiz import AssessmentResult, QuizQuestion
from models.student_profile import StudentProfile
from services.learning_loop import adaptive_learning_loop
from services.learning_state import (
    COMPLETED_ASSESSMENT_IDS_STATE_KEY,
    MASTERY_ATTEMPT_STATE_KEY,
    QUIZ_QUESTIONS_STATE_KEY,
    QUIZ_RESPONSES_STATE_KEY,
    QUIZ_RESPONSES_STATE_KEY,
    QUIZ_RESULT_STATE_KEY,
    LearningStateService,
)
from services.mastery_service import MasteryService
from services.persistence_service import PersistenceService
from services.quiz_service import QuizService
from sub_agents.tutor_agent import tutor_agent
from sub_agents.quiz_agent import quiz_agent


@pytest.fixture(autouse=True)
def isolate_pre_mvp4_mastery_unit_tests(monkeypatch):
    monkeypatch.setattr(PersistenceService, "complete_assessment", lambda *_args, **_kwargs: {})


class FakeToolContext:
    def __init__(self, user_id="student-123"):
        self.user_id = user_id
        self.state = {}
        self.actions = SimpleNamespace(escalate=None, skip_summarization=None)


def profile_plan(target=80):
    profile = StudentProfile(
        student_id="student-123",
        student_name="Maya",
        course_name="Biology",
        grade="Grade 10",
        current_topic="Photosynthesis",
        learning_objective="Explain photosynthesis.",
        target_mastery=target,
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
        target_mastery=target,
        recommended_strategy="Use diagrams.",
        planned_learning_steps=[
            {
                "title": "Review carbon fixation",
                "description": "Trace carbon dioxide through the Calvin cycle.",
                "concept": "carbon fixation",
            }
        ],
        next_planned_action="Explain carbon fixation.",
    )
    return profile, plan


def context_with_plan(target=80):
    context = FakeToolContext()
    _, plan = profile_plan(target)
    context.state["student_profile"] = plan.model_dump(mode="json")
    # Save plan directly under the state key used by the learning service.
    context.state["learning_plan"] = plan.model_dump(mode="json")
    context.state["target_mastery"] = target
    context.state[MASTERY_ATTEMPT_STATE_KEY] = 0
    context.state[COMPLETED_ASSESSMENT_IDS_STATE_KEY] = []
    questions = quiz_questions()
    context.state[QUIZ_QUESTIONS_STATE_KEY] = [
        question.model_dump(mode="json") for question in questions
    ]
    context.state[QUIZ_RESPONSES_STATE_KEY] = {
        question.question_id: "Calvin cycle" for question in questions
    }
    return context


def quiz_questions():
    return [
        QuizQuestion(
            question_id=f"q-{index}",
            question=question,
            question_type="multiple_choice",
            options=["Calvin cycle", "Krebs cycle", "Glycolysis"],
            expected_answer="Calvin cycle",
            concept_tested="carbon fixation",
            difficulty="easy",
        )
        for index, question in enumerate(
            ["Where does carbon fixation occur?", "Which cycle fixes carbon?", "What makes sugars?"]
        )
    ]


def assessment(student_id="student-123", topic="Photosynthesis", attempt=1, score=60):
    correct = min(3, int(score * 3 / 100))
    score = round(correct / 3 * 100, 1)
    return AssessmentResult(
        student_id=student_id,
        topic=topic,
        attempt_number=attempt,
        total_questions=3,
        correct_answers=correct,
        score_percentage=score,
        concept_results=[
            {
                "concept": "carbon fixation",
                "correct": index < correct,
                "feedback": "Review." if index >= correct else "Correct.",
            }
            for index in range(3)
        ],
        identified_weaknesses=["carbon fixation"],
        feedback=f"Attempt {attempt} needs review.",
        recommended_strategy="WORKED_EXAMPLE",
        assessment_status="PENDING_MASTERY",
    )


def test_tutor_agent_uses_application_selected_strategy(monkeypatch):
    context = context_with_plan()
    context.state["selected_teaching_strategy"] = "WORKED_EXAMPLE"
    _, plan = profile_plan()
    context.state["learning_plan"] = plan.model_dump(mode="json")

    async def fake_explain(self, plan, strategy, weak, feedback, mastery, attempts):
        assert strategy is TeachingStrategy.WORKED_EXAMPLE
        assert weak == ["carbon fixation"]
        return SimpleNamespace(
            model_dump=lambda mode="json": {
                "explanation": "Solved example: carbon dioxide enters the Calvin cycle and becomes sugar.",
                "key_concepts": ["carbon fixation"],
                "check_for_understanding": "Which molecule begins the Calvin cycle?",
            }
        )

    monkeypatch.setattr(
        "sub_agents.tutor_agent.TutorService.explain",
        fake_explain,
    )
    result = asyncio.run(
        __import__(
            "sub_agents.tutor_agent",
            fromlist=["teach_current_topic"],
        ).teach_current_topic(context)
    )
    assert result["key_concepts"] == ["carbon fixation"]


@pytest.mark.parametrize(
    ("attempt", "expected"),
    [
        (1, TeachingStrategy.WORKED_EXAMPLE),
        (2, TeachingStrategy.VISUAL_EXPLANATION),
        (3, TeachingStrategy.SIMPLER_ANALOGY),
    ],
)
def test_strategy_changes_between_iterations(attempt, expected):
    assert MasteryService.select_strategy(attempt) == expected


def test_multiple_choice_scoring_is_deterministic(monkeypatch):
    async def no_call(*_args, **_kwargs):
        raise AssertionError("Short-answer evaluator should not run")

    monkeypatch.setattr(QuizService, "_evaluate_short_answer", no_call)
    questions = quiz_questions()
    result = asyncio.run(
        QuizService().evaluate_answers(
            "student-123",
            "Photosynthesis",
            1,
            questions,
            {question.question_id: "Calvin cycle" for question in questions},
        )
    )
    assert result.score_percentage == 100
    assert result.correct_answers == 3


def test_quiz_generation_uses_learning_objective(monkeypatch):
    async def fake_request_json(system_prompt, user_prompt):
        payload = __import__("json").loads(user_prompt)
        assert payload["topic"] == "Photosynthesis"
        assert payload["learning_objective"] == "Explain photosynthesis."
        assert "carbon fixation" in payload["identified_knowledge_gaps"]
        return {
            "questions": [
                {
                    "question_id": f"q-{index}",
                    "question": f"Which concept applies to carbon fixation {index + 1}?",
                    "question_type": "multiple_choice",
                    "options": ["Calvin cycle", "Krebs cycle"],
                    "expected_answer": "Calvin cycle",
                    "concept_tested": "carbon fixation",
                    "difficulty": "medium",
                }
                for index in range(3)
            ]
        }

    monkeypatch.setattr(
        "services.quiz_service.request_json",
        fake_request_json,
    )
    _, plan = profile_plan()
    questions = asyncio.run(
        QuizService().generate_questions(plan, question_count=3)
    )
    assert len(questions) == 3
    assert all(question.expected_answer for question in questions)


def test_short_answer_evaluation(monkeypatch):
    async def fake_request_json(_system_prompt, user_prompt):
        payload = __import__("json").loads(user_prompt)
        assert payload["student_answer"] == "Carbon dioxide is fixed in the Calvin cycle."
        return {
            "correct": True,
            "feedback": "Correct: the Calvin cycle fixes carbon dioxide.",
        }

    monkeypatch.setattr(
        "services.quiz_service.request_json",
        fake_request_json,
    )
    question = QuizQuestion(
        question_id="q-1",
        question="Where is carbon fixed?",
        question_type="short_answer",
        options=[],
        expected_answer="The Calvin cycle",
        concept_tested="carbon fixation",
        difficulty="medium",
    )
    result = asyncio.run(
        QuizService().evaluate_answers(
            "student-123",
            "Photosynthesis",
            1,
            [question],
            {"q-1": "Carbon dioxide is fixed in the Calvin cycle."},
        )
    )
    assert result.correct_answers == 1
    assert result.score_percentage == 100


def test_live_model_style_quiz_fields_are_normalized():
    question = QuizQuestion.model_validate(
        {
            "question_id": 1,
            "question": "What role does chlorophyll play?",
            "question_type": "short-answer",
            "options": None,
            "expected_answer": "It absorbs light energy.",
            "concept_tested": "chlorophyll",
            "difficulty": "medium",
        }
    )
    assert question.question_id == "1"
    assert question.question_type == "short_answer"
    assert question.options == []


def test_below_target_triggers_reteaching():
    context = context_with_plan()
    transition = MasteryService().evaluate(assessment(score=60), context)
    assert transition.status == MasteryStatus.IN_REMEDIATION
    assert transition.terminal is False
    assert transition.selected_strategy == TeachingStrategy.WORKED_EXAMPLE


def test_mastery_achieved_terminates_loop():
    context = context_with_plan()
    transition = MasteryService().evaluate(assessment(score=100), context)
    assert transition.status == MasteryStatus.MASTERED
    assert transition.terminal is True


def test_attempt_cap_returns_needs_teacher():
    context = context_with_plan()
    context.state[MASTERY_ATTEMPT_STATE_KEY] = 3
    transition = MasteryService().evaluate(
        assessment(attempt=4, score=50),
        context,
    )
    assert transition.status == MasteryStatus.NEEDS_TEACHER
    assert transition.terminal is True
    assert transition.selected_strategy == TeachingStrategy.NEEDS_TEACHER


def test_assessment_is_not_counted_twice():
    context = context_with_plan()
    MasteryService().evaluate(assessment(score=100), context)
    with pytest.raises(ValueError, match="already counted"):
        MasteryService().evaluate(assessment(score=100), context)


def test_identity_and_topic_consistency():
    context = context_with_plan()
    with pytest.raises(ValueError, match="session student"):
        MasteryService().evaluate(
            assessment(student_id="different-student", score=100),
            context,
        )
    with pytest.raises(ValueError, match="current learning topic"):
        MasteryService().evaluate(
            assessment(topic="Respiration", score=100),
            context,
        )


def test_actual_loop_configuration():
    assert isinstance(adaptive_learning_loop, LoopAgent)
    assert adaptive_learning_loop.name == "adaptive_learning_loop"
    assert adaptive_learning_loop.max_iterations == 4
    assert [agent.name for agent in adaptive_learning_loop.sub_agents] == [
        "tutor_agent",
        "quiz_agent",
        "mastery_controller",
    ]
    assert tutor_agent.name == "tutor_agent"
    assert quiz_agent.name == "quiz_agent"
