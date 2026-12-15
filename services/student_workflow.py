"""ADK tools for student onboarding and diagnostic assessment."""

from google.adk.tools import ToolContext

from config.learning_config import DEFAULT_TARGET_MASTERY
from models.diagnostic import (
    DiagnosticAnswer,
    DiagnosticQuestion,
)
from models.curriculum import CurriculumPlan
from models.student_profile import StudentProfile
from services.diagnostic_assessment import (
    DiagnosticAssessmentService,
    build_diagnostic_result,
)
from services.learning_state import LearningStateService
from services.persistence_service import PersistenceService
from services.learning_loop import adaptive_learning_loop
from sub_agents.quiz_agent import submit_quiz_answer as submit_loop_quiz_answer


def save_student_profile(
    student_name: str,
    course_name: str,
    grade: str,
    current_topic: str,
    learning_objective: str,
    tool_context: ToolContext,
    target_mastery: int = DEFAULT_TARGET_MASTERY,
) -> dict[str, object]:
    """Save onboarding details; the ADK user ID supplies student_id."""
    profile = StudentProfile(
        student_id=tool_context.user_id,
        student_name=student_name,
        course_name=course_name,
        grade=grade,
        current_topic=current_topic,
        learning_objective=learning_objective,
        target_mastery=target_mastery,
    )
    PersistenceService().save_student_profile(profile)
    LearningStateService.save_profile(profile, tool_context)
    return {
        "status": "profile_saved",
        "student_name": profile.student_name,
        "course_name": profile.course_name,
        "current_topic": profile.current_topic,
        "target_mastery": profile.target_mastery,
    }


async def start_diagnostic(tool_context: ToolContext) -> dict[str, object]:
    """Generate a topic-specific diagnostic and present its first question."""
    try:
        profile = LearningStateService.get_profile(tool_context)
    except ValueError:
        restored = restore_student_learning_state(tool_context)
        if not restored.get("restored"):
            raise ValueError("Save the student profile before starting this step.")
        profile = LearningStateService.get_profile(tool_context)
    questions = await DiagnosticAssessmentService().generate_questions(profile)
    LearningStateService.start_diagnostic(
        [question.model_dump(mode="json") for question in questions],
        tool_context,
    )
    return _question_for_student(questions[0], 0, len(questions))


async def submit_diagnostic_answer(
    answer: str,
    tool_context: ToolContext,
) -> dict[str, object]:
    """Evaluate an answer and present the next question or final results."""
    profile = LearningStateService.get_profile(tool_context)
    question_data, index, saved_answers = (
        LearningStateService.get_diagnostic_progress(tool_context)
    )
    question = DiagnosticQuestion.model_validate(question_data[index])
    evaluated = await DiagnosticAssessmentService().assess_answer(
        profile, question, answer
    )
    saved_answers.append(evaluated.model_dump(mode="json"))
    next_index = index + 1

    if next_index < len(question_data):
        LearningStateService.record_diagnostic_answer(
            saved_answers,
            next_index,
            tool_context,
        )
        next_question = DiagnosticQuestion.model_validate(question_data[next_index])
        return _question_for_student(next_question, next_index, len(question_data))

    result = build_diagnostic_result(
        [DiagnosticAnswer.model_validate(item) for item in saved_answers]
    )
    LearningStateService.record_diagnostic_answer(
        saved_answers,
        next_index,
        tool_context,
    )
    LearningStateService.complete_diagnostic(result, tool_context)
    PersistenceService().record_diagnostic_score(profile, result.score_percentage)
    return {
        "status": "diagnostic_complete",
        "score_percentage": result.score_percentage,
        "questions_answered": result.questions_answered,
        "identified_knowledge_gaps": result.identified_knowledge_gaps,
        "concepts_understood": result.concepts_understood,
        "feedback": [item.feedback for item in result.answers],
    }


def _question_for_student(
    question: DiagnosticQuestion,
    index: int,
    total: int,
) -> dict[str, object]:
    return {
        "status": "diagnostic_in_progress",
        "question_number": index + 1,
        "total_questions": total,
        "question": question.question,
    }


async def start_adaptive_learning_loop(
    tool_context: ToolContext,
) -> dict[str, object]:
    """Enter the actual ADK loop only after a validated learning plan exists."""
    plan = LearningStateService.start_learning_loop(tool_context)
    tool_context.actions.transfer_to_agent = adaptive_learning_loop.name
    tool_context.actions.skip_summarization = True
    return {
        "status": "adaptive_learning_started",
        "topic": plan.current_topic,
        "target_mastery": plan.target_mastery,
        "next_planned_action": plan.next_planned_action,
    }


def restore_student_learning_state(
    tool_context: ToolContext,
) -> dict[str, object]:
    """Restore durable student and topic state after an ADK session restart."""
    data = PersistenceService().restore_student_context(tool_context.user_id)
    if data is None:
        return {"restored": False, "reason": "student_not_found"}

    student_data = data["student"]
    progress_data = data.get("progress")
    plan_data = data.get("learning_plan")
    if not isinstance(student_data, dict):
        raise ValueError("Persisted student profile is invalid.")

    topic = (
        str(progress_data["current_topic"])
        if isinstance(progress_data, dict)
        else str(plan_data["topic"]) if isinstance(plan_data, dict) else ""
    )
    objective = (
        str(plan_data["learning_objectives"][0])
        if isinstance(plan_data, dict) and plan_data["learning_objectives"]
        else "Continue studying the current course topic."
    )
    target_mastery = (
        int(progress_data["target_mastery"])
        if isinstance(progress_data, dict)
        else int(plan_data["target_mastery"])
        if isinstance(plan_data, dict)
        else 80
    )
    profile = StudentProfile(
        student_id=tool_context.user_id,
        student_name=student_data["name"],
        course_name=student_data["course"],
        grade=student_data["grade"],
        current_topic=topic or "Unselected topic",
        learning_objective=objective,
        target_mastery=target_mastery,
    )
    LearningStateService.save_profile(profile, tool_context)
    if isinstance(plan_data, dict):
        plan = CurriculumPlan(
            student_id=profile.student_id,
            course_name=profile.course_name,
            grade=profile.grade,
            current_topic=plan_data["topic"],
            learning_objective=objective,
            diagnostic_score=(
                float(progress_data["diagnostic_score"])
                if isinstance(progress_data, dict)
                else 0
            ),
            identified_knowledge_gaps=plan_data["knowledge_gaps"],
            concepts_understood=[],
            target_mastery=int(plan_data["target_mastery"]),
            recommended_strategy=(
                str(progress_data.get("current_teaching_strategy"))
                if isinstance(progress_data, dict)
                and progress_data.get("current_teaching_strategy")
                else "Use the persisted learning steps."
            ),
            planned_learning_steps=plan_data["learning_steps"],
            next_planned_action=(
                str(progress_data.get("next_action"))
                if isinstance(progress_data, dict)
                and progress_data.get("next_action")
                else "Continue the current learning objective."
            ),
        )
        tool_context.state["learning_plan"] = plan.model_dump(mode="json")
        tool_context.state["learning_status"] = (
            str(progress_data.get("mastery_status", "IN_PROGRESS")).lower()
            if isinstance(progress_data, dict)
            else "plan_ready"
        )
        tool_context.state["mastery_state"] = (
            str(progress_data.get("mastery_status", "NOT_STARTED"))
            if isinstance(progress_data, dict)
            else "NOT_STARTED"
        )
        tool_context.state["mastery_attempt_count"] = (
            int(progress_data.get("attempts", 0))
            if isinstance(progress_data, dict)
            else 0
        )
        tool_context.state["current_mastery"] = (
            float(progress_data.get("current_mastery", 0))
            if isinstance(progress_data, dict)
            else 0
        )
        tool_context.state["selected_teaching_strategy"] = (
            str(progress_data.get("current_teaching_strategy", "STANDARD_EXPLANATION"))
            if isinstance(progress_data, dict)
            else "STANDARD_EXPLANATION"
        )
        tool_context.state["next_planned_action"] = plan.next_planned_action
        history = PersistenceService().get_attempt_history(
            profile.student_id, plan.current_topic
        )
        tool_context.state["completed_assessment_ids"] = [
            f"{profile.student_id}:{plan.current_topic}:{item['attempt_number']}"
            for item in history
        ]
        latest = data.get("latest_assessment")
        if isinstance(latest, dict):
            tool_context.state["last_assessment"] = latest

    return {
        "restored": True,
        "student_name": profile.student_name,
        "course_name": profile.course_name,
        "current_topic": profile.current_topic,
        "mastery_status": tool_context.state.get("mastery_state"),
        "attempts": tool_context.state.get("mastery_attempt_count", 0),
        "next_action": tool_context.state.get("next_planned_action"),
    }


async def submit_adaptive_quiz_answer(
    answer: str,
    tool_context: ToolContext,
) -> dict[str, object]:
    """Submit one real student answer and resume the adaptive learning loop."""
    result = await submit_loop_quiz_answer(answer, tool_context)
    tool_context.actions.transfer_to_agent = adaptive_learning_loop.name
    tool_context.actions.skip_summarization = True
    return result
