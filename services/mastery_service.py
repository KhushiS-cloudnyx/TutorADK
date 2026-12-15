"""Deterministic mastery updates and attempt transitions."""

from google.adk.tools import ToolContext

from config.learning_config import (
    MAX_LEARNING_ATTEMPTS,
    MasteryStatus,
    TeachingStrategy,
)
from models.mastery import MasteryTransition
from models.quiz import AssessmentResult
from services.learning_state import (
    COMPLETED_ASSESSMENT_IDS_STATE_KEY,
    LEARNING_STATUS_STATE_KEY,
    MASTERY_ATTEMPT_STATE_KEY,
    MASTERY_STATE_KEY,
    NEXT_PLANNED_ACTION_STATE_KEY,
    SELECTED_STRATEGY_STATE_KEY,
    TARGET_MASTERY_STATE_KEY,
    QUIZ_QUESTIONS_STATE_KEY,
    QUIZ_RESPONSES_STATE_KEY,
    LearningStateService,
)
from services.persistence_service import PersistenceService
from services.quiz_service import make_assessment_id


class MasteryService:
    def __init__(self, persistence: PersistenceService | None = None):
        self.persistence = persistence or PersistenceService()

    def evaluate(
        self,
        assessment: AssessmentResult,
        tool_context: ToolContext,
        max_attempts: int = MAX_LEARNING_ATTEMPTS,
    ) -> MasteryTransition:
        plan = LearningStateService.get_learning_plan(tool_context)
        if assessment.student_id != tool_context.user_id:
            raise ValueError("Assessment student does not match the session student.")
        if assessment.topic != plan.current_topic:
            raise ValueError("Assessment topic does not match the current learning topic.")

        target = plan.target_mastery
        if tool_context.state.get(TARGET_MASTERY_STATE_KEY) != target:
            raise ValueError("Session target mastery does not match the learning plan.")

        assessment_id = make_assessment_id(
            assessment.student_id,
            assessment.topic,
            assessment.attempt_number,
        )
        completed = LearningStateService.get_completed_assessment_ids(tool_context)
        if assessment_id in completed:
            raise ValueError("This assessment result was already counted.")

        if not 1 <= assessment.attempt_number <= max_attempts:
            raise ValueError("Assessment attempt number is outside the allowed range.")

        session_attempt = LearningStateService.get_attempt_count(tool_context)
        if assessment.attempt_number != session_attempt + 1:
            raise ValueError("Assessment attempt number is not sequential.")

        calculated_score = round(
            assessment.correct_answers / assessment.total_questions * 100,
            1,
        )
        if abs(calculated_score - assessment.score_percentage) > 0.1:
            raise ValueError("Assessment score does not match its question results.")

        new_attempt = session_attempt + 1
        if calculated_score >= target:
            status = MasteryStatus.MASTERED
            strategy = TeachingStrategy.STANDARD_EXPLANATION
            next_action = "The current topic is mastered. Continue to the next planned topic."
            terminal = True
        elif new_attempt >= max_attempts:
            status = MasteryStatus.NEEDS_TEACHER
            strategy = TeachingStrategy.NEEDS_TEACHER
            next_action = "A teacher review is required. Do not advance to another topic."
            terminal = True
        else:
            status = MasteryStatus.IN_REMEDIATION
            strategy = self.select_strategy(new_attempt)
            next_action = "Reteach the weak concepts, then generate a new quiz."
            terminal = False

        transition = MasteryTransition(
            student_id=assessment.student_id,
            topic=assessment.topic,
            assessment_id=assessment_id,
            attempt_number=new_attempt,
            score_percentage=calculated_score,
            target_mastery=target,
            current_mastery=calculated_score,
            status=status,
            selected_strategy=strategy,
            next_planned_action=next_action,
            terminal=terminal,
        )
        questions_data = tool_context.state.get(QUIZ_QUESTIONS_STATE_KEY)
        student_answers = tool_context.state.get(QUIZ_RESPONSES_STATE_KEY)
        if not isinstance(questions_data, list) or not isinstance(student_answers, dict):
            raise ValueError("Completed quiz questions and answers are missing.")
        previous_strategy = tool_context.state.get(
            SELECTED_STRATEGY_STATE_KEY,
            TeachingStrategy.STANDARD_EXPLANATION.value,
        )
        self.persistence.complete_assessment(
            student_id=assessment.student_id,
            topic=assessment.topic,
            attempt_number=new_attempt,
            questions=questions_data,
            student_answers=student_answers,
            correct_answers=assessment.correct_answers,
            score_percentage=calculated_score,
            identified_weaknesses=assessment.identified_weaknesses,
            feedback=assessment.feedback,
            teaching_strategy=str(previous_strategy),
            mastery_status=status.value,
            target_mastery=target,
            next_action=next_action,
        )

        tool_context.state[MASTERY_ATTEMPT_STATE_KEY] = new_attempt
        tool_context.state[COMPLETED_ASSESSMENT_IDS_STATE_KEY] = [
            *completed,
            assessment_id,
        ]
        tool_context.state["current_mastery"] = calculated_score
        tool_context.state[MASTERY_STATE_KEY] = status.value
        tool_context.state[SELECTED_STRATEGY_STATE_KEY] = strategy.value
        tool_context.state[NEXT_PLANNED_ACTION_STATE_KEY] = next_action
        tool_context.state[LEARNING_STATUS_STATE_KEY] = status.value.lower()
        tool_context.state["last_assessment"] = assessment.model_dump(mode="json")
        return transition

    @staticmethod
    def select_strategy(attempt_number: int) -> TeachingStrategy:
        if attempt_number == 1:
            return TeachingStrategy.WORKED_EXAMPLE
        if attempt_number == 2:
            return TeachingStrategy.VISUAL_EXPLANATION
        if attempt_number >= 3:
            return TeachingStrategy.SIMPLER_ANALOGY
        return TeachingStrategy.STANDARD_EXPLANATION
