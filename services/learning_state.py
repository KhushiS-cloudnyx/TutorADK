"""Deterministic student and learning progress state management."""

from typing import Any

from google.adk.agents.readonly_context import ReadonlyContext
from google.adk.tools import ToolContext

from models.curriculum import CurriculumPlan
from models.diagnostic import DiagnosticResult
from models.student_profile import StudentProfile

PROFILE_STATE_KEY = "student_profile"
DIAGNOSTIC_QUESTIONS_STATE_KEY = "diagnostic_questions"
DIAGNOSTIC_INDEX_STATE_KEY = "diagnostic_question_index"
DIAGNOSTIC_ANSWERS_STATE_KEY = "diagnostic_answers"
DIAGNOSTIC_RESULT_STATE_KEY = "diagnostic_result"
LEARNING_PLAN_STATE_KEY = "learning_plan"
LEARNING_STATUS_STATE_KEY = "learning_status"
CURRENT_TOPIC_STATE_KEY = "current_topic"
TARGET_MASTERY_STATE_KEY = "target_mastery"
QUIZ_QUESTIONS_STATE_KEY = "quiz_questions"
QUIZ_INDEX_STATE_KEY = "quiz_question_index"
QUIZ_RESPONSES_STATE_KEY = "quiz_responses"
QUIZ_RESULT_STATE_KEY = "quiz_result"
MASTERY_STATE_KEY = "mastery_state"
MASTERY_ATTEMPT_STATE_KEY = "mastery_attempt_count"
COMPLETED_ASSESSMENT_IDS_STATE_KEY = "completed_assessment_ids"
SELECTED_STRATEGY_STATE_KEY = "selected_teaching_strategy"
NEXT_PLANNED_ACTION_STATE_KEY = "next_planned_action"


class LearningStateService:
    """Store validated state as JSON-serializable values in an ADK session."""

    @staticmethod
    def save_profile(profile: StudentProfile, context: ToolContext) -> None:
        context.state[PROFILE_STATE_KEY] = profile.model_dump(mode="json")
        context.state[CURRENT_TOPIC_STATE_KEY] = profile.current_topic
        context.state[TARGET_MASTERY_STATE_KEY] = profile.target_mastery
        context.state[LEARNING_STATUS_STATE_KEY] = "onboarding_complete"
        context.state[DIAGNOSTIC_ANSWERS_STATE_KEY] = []
        context.state[DIAGNOSTIC_INDEX_STATE_KEY] = 0
        context.state[DIAGNOSTIC_QUESTIONS_STATE_KEY] = None
        context.state[DIAGNOSTIC_RESULT_STATE_KEY] = None
        context.state[LEARNING_PLAN_STATE_KEY] = None
        context.state[MASTERY_STATE_KEY] = None
        context.state[MASTERY_ATTEMPT_STATE_KEY] = 0
        context.state[COMPLETED_ASSESSMENT_IDS_STATE_KEY] = []
        context.state[SELECTED_STRATEGY_STATE_KEY] = None
        context.state[QUIZ_QUESTIONS_STATE_KEY] = None
        context.state[QUIZ_INDEX_STATE_KEY] = 0
        context.state[QUIZ_RESPONSES_STATE_KEY] = {}
        context.state[QUIZ_RESULT_STATE_KEY] = None

    @staticmethod
    def get_profile(context: ReadonlyContext) -> StudentProfile:
        data = context.state.get(PROFILE_STATE_KEY)
        if not isinstance(data, dict):
            raise ValueError("Save the student profile before starting this step.")
        return StudentProfile.model_validate(data)

    @staticmethod
    def start_diagnostic(
        questions: list[dict[str, Any]],
        context: ToolContext,
    ) -> None:
        if not questions:
            raise ValueError("A diagnostic must contain at least one question.")
        context.state[DIAGNOSTIC_QUESTIONS_STATE_KEY] = questions
        context.state[DIAGNOSTIC_INDEX_STATE_KEY] = 0
        context.state[DIAGNOSTIC_ANSWERS_STATE_KEY] = []
        context.state[DIAGNOSTIC_RESULT_STATE_KEY] = None
        context.state[LEARNING_PLAN_STATE_KEY] = None
        context.state[LEARNING_STATUS_STATE_KEY] = "diagnostic_in_progress"

    @staticmethod
    def get_diagnostic_progress(
        context: ToolContext,
    ) -> tuple[list[dict[str, Any]], int, list[dict[str, Any]]]:
        questions = context.state.get(DIAGNOSTIC_QUESTIONS_STATE_KEY)
        index = context.state.get(DIAGNOSTIC_INDEX_STATE_KEY)
        answers = context.state.get(DIAGNOSTIC_ANSWERS_STATE_KEY)
        if not isinstance(questions, list) or not isinstance(index, int):
            raise ValueError("Start a diagnostic before submitting an answer.")
        if not isinstance(answers, list):
            raise ValueError("Diagnostic answers are missing from session state.")
        if index >= len(questions):
            raise ValueError("The diagnostic is already complete.")
        return questions, index, answers

    @staticmethod
    def record_diagnostic_answer(
        answers: list[dict[str, Any]],
        next_index: int,
        context: ToolContext,
    ) -> None:
        context.state[DIAGNOSTIC_ANSWERS_STATE_KEY] = answers
        context.state[DIAGNOSTIC_INDEX_STATE_KEY] = next_index

    @staticmethod
    def complete_diagnostic(
        result: DiagnosticResult,
        context: ToolContext,
    ) -> None:
        context.state[DIAGNOSTIC_RESULT_STATE_KEY] = result.model_dump(mode="json")
        context.state[LEARNING_STATUS_STATE_KEY] = "diagnostic_complete"

    @staticmethod
    def get_diagnostic_result(context: ReadonlyContext) -> DiagnosticResult:
        data = context.state.get(DIAGNOSTIC_RESULT_STATE_KEY)
        if not isinstance(data, dict):
            raise ValueError("Complete the diagnostic before planning a curriculum.")
        return DiagnosticResult.model_validate(data)

    @staticmethod
    def save_learning_plan(
        plan: CurriculumPlan,
        context: ToolContext,
    ) -> None:
        profile = LearningStateService.get_profile(context)
        LearningStateService.get_diagnostic_result(context)
        expected = {
            "student_id": profile.student_id,
            "course_name": profile.course_name,
            "grade": profile.grade,
            "current_topic": profile.current_topic,
            "learning_objective": profile.learning_objective,
            "target_mastery": profile.target_mastery,
        }
        actual = plan.model_dump(mode="json")
        for field, value in expected.items():
            if actual[field] != value:
                raise ValueError(
                    f"The learning plan's {field} does not match the student profile."
                )
        context.state[LEARNING_PLAN_STATE_KEY] = plan.model_dump(mode="json")
        context.state[CURRENT_TOPIC_STATE_KEY] = plan.current_topic
        context.state[TARGET_MASTERY_STATE_KEY] = plan.target_mastery
        context.state[LEARNING_STATUS_STATE_KEY] = "plan_ready"

    @staticmethod
    def start_learning_loop(context: ToolContext) -> CurriculumPlan:
        plan = LearningStateService.get_learning_plan(context)
        if context.state.get(MASTERY_ATTEMPT_STATE_KEY) is None:
            context.state[MASTERY_ATTEMPT_STATE_KEY] = 0
        if context.state.get(MASTERY_STATE_KEY) in {"MASTERED", "NEEDS_TEACHER"}:
            raise ValueError("This topic is complete or requires teacher review.")
        if context.state.get(COMPLETED_ASSESSMENT_IDS_STATE_KEY) is None:
            context.state[COMPLETED_ASSESSMENT_IDS_STATE_KEY] = []
        context.state[QUIZ_QUESTIONS_STATE_KEY] = None
        context.state[QUIZ_RESPONSES_STATE_KEY] = {}
        context.state[QUIZ_RESULT_STATE_KEY] = None
        context.state[LEARNING_STATUS_STATE_KEY] = "learning_in_progress"
        if context.state.get(MASTERY_STATE_KEY) is None:
            context.state[MASTERY_STATE_KEY] = "NOT_STARTED"
            context.state[SELECTED_STRATEGY_STATE_KEY] = "STANDARD_EXPLANATION"
        context.state.setdefault(
            NEXT_PLANNED_ACTION_STATE_KEY,
            plan.next_planned_action,
        )
        return plan

    @staticmethod
    def get_learning_plan(context: ReadonlyContext) -> CurriculumPlan:
        data = context.state.get(LEARNING_PLAN_STATE_KEY)
        if not isinstance(data, dict):
            raise ValueError("Complete the diagnostic and curriculum plan first.")
        return CurriculumPlan.model_validate(data)

    @staticmethod
    def get_attempt_count(context: ReadonlyContext) -> int:
        value = context.state.get(MASTERY_ATTEMPT_STATE_KEY, 0)
        return value if isinstance(value, int) and value >= 0 else 0

    @staticmethod
    def get_completed_assessment_ids(context: ReadonlyContext) -> list[str]:
        value = context.state.get(COMPLETED_ASSESSMENT_IDS_STATE_KEY, [])
        return value if isinstance(value, list) else []
