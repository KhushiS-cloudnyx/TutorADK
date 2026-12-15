"""MCP tools for least-privilege access to persistent learning records."""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
from sqlalchemy.exc import SQLAlchemyError

from config.learning_config import (
    MAX_LEARNING_ATTEMPTS,
    MasteryStatus,
)
from services.authorization import require_teacher_access
from services.persistence_service import PersistenceService
from services.progress_reporting import (
    ProgressReportingService,
)

_service_override: PersistenceService | None = None


def set_persistence_service(service: PersistenceService | None) -> None:
    """Inject a test service; production uses the configured database factory."""
    global _service_override
    _service_override = service


def get_persistence_service() -> PersistenceService:
    return _service_override or PersistenceService()


class _Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class StudentIdInput(_Input):
    student_id: str = Field(min_length=1, max_length=128)


class TopicInput(StudentIdInput):
    topic: str = Field(min_length=1, max_length=200)


class MasteryUpdateInput(TopicInput):
    current_mastery: float = Field(ge=0, le=100)
    mastery_status: str

    @field_validator("mastery_status")
    @classmethod
    def valid_status(cls, value: str) -> str:
        try:
            return MasteryStatus(value).value
        except ValueError as error:
            raise ValueError("Unsupported mastery status.") from error


class AssessmentSaveInput(TopicInput):
    attempt_number: int = Field(ge=1)
    questions: list[dict[str, Any]] = Field(min_length=1, max_length=20)
    student_answers: dict[str, str]
    score_percentage: float = Field(ge=0, le=100)
    correct_answers: int = Field(ge=0)
    feedback: str = Field(min_length=1, max_length=4000)
    identified_weaknesses: list[str] = Field(default_factory=list, max_length=50)
    teaching_strategy: str = Field(min_length=1, max_length=80)
    assessment_status: str = Field(min_length=1, max_length=40)


class PlanUpdateInput(TopicInput):
    learning_objectives: list[str] | None = Field(default=None, max_length=20)
    knowledge_gaps: list[str] | None = Field(default=None, max_length=50)
    learning_steps: list[dict[str, Any]] | None = Field(default=None, max_length=30)
    target_mastery: int | None = Field(default=None, ge=1, le=100)
    plan_status: Literal["ACTIVE", "COMPLETED", "SUPERSEDED", "PAUSED"] | None = None


class HistoryInput(StudentIdInput):
    topic: str | None = Field(default=None, min_length=1, max_length=200)
    limit: int = Field(default=50, ge=1, le=100)


class EscalationCreateInput(TopicInput):
    teacher_id: str = Field(min_length=1, max_length=128)
    reason: str = Field(min_length=1, max_length=4000)
    total_attempts: int = Field(ge=1, le=100)
    previous_strategies: list[str] = Field(default_factory=list, max_length=20)
    latest_score: float = Field(ge=0, le=100)
    previous_scores: list[float] = Field(default_factory=list, max_length=100)
    target_mastery: int | None = Field(default=None, ge=1, le=100)
    current_mastery: float | None = Field(default=None, ge=0, le=100)


class EscalationListInput(_Input):
    teacher_id: str = Field(min_length=1, max_length=128)
    student_id: str | None = Field(default=None, min_length=1, max_length=128)
    topic: str | None = Field(default=None, min_length=1, max_length=200)
    course: str | None = Field(default=None, min_length=1, max_length=160)
    escalation_status: Literal["OPEN", "IN_PROGRESS", "RESOLVED"] | None = None


class TrendInput(HistoryInput):
    pass


class ClassProgressInput(_Input):
    teacher_id: str = Field(min_length=1, max_length=128)
    course: str = Field(min_length=1, max_length=160)
    academic_level: str | None = Field(default=None, min_length=1, max_length=80)


class TeacherStudentInput(_Input):
    teacher_id: str = Field(min_length=1, max_length=128)
    student_id: str = Field(min_length=1, max_length=128)


class EscalationUpdateInput(_Input):
    teacher_id: str = Field(min_length=1, max_length=128)
    escalation_id: str = Field(min_length=1, max_length=36)
    escalation_status: Literal["IN_PROGRESS", "RESOLVED"] | None = None
    teacher_note: str | None = Field(default=None, min_length=1, max_length=4000)
    resolution_notes: str | None = Field(default=None, min_length=1, max_length=4000)


def _validate(model: type[BaseModel], payload: dict[str, Any]) -> BaseModel:
    return model.model_validate(payload)


def _error(code: str, message: str) -> dict[str, Any]:
    return {"ok": False, "error": {"code": code, "message": message}}


def _invoke(operation, *args, **kwargs) -> dict[str, Any]:
    try:
        result = operation(*args, **kwargs)
    except ValidationError as error:
        details = [
            {"field": ".".join(str(item) for item in issue["loc"]), "message": issue["msg"]}
            for issue in error.errors()
        ]
        return _error("VALIDATION_ERROR", str(details))
    except ValueError as error:
        return _error("INVALID_OPERATION", str(error))
    except PermissionError:
        return _error("FORBIDDEN", "Teacher authorization is required.")
    except SQLAlchemyError:
        return _error(
            "DATABASE_ERROR",
            "The database operation failed. Check database availability and constraints.",
        )
    return {"ok": True, "data": result}


def get_student_profile(student_id: str) -> dict[str, Any]:
    """Get one student's basic profile and current topic; does not return history."""
    def operation() -> dict[str, Any]:
        data = get_persistence_service().get_student_profile(
            _validate(StudentIdInput, {"student_id": student_id}).student_id
        )
        if data is None:
            raise ValueError("Student record was not found.")
        return data

    return _invoke(operation)


def get_student_progress(
    student_id: str,
    topic: str | None = None,
) -> dict[str, Any]:
    """Get current mastery, target, attempts, pacing, strategy, and next action."""
    def operation() -> dict[str, Any]:
        student_id_valid = _validate(StudentIdInput, {"student_id": student_id}).student_id
        if get_persistence_service().get_student_profile(student_id_valid) is None:
            raise ValueError("Student record was not found.")
        data = get_persistence_service().get_student_progress(student_id_valid, topic)
        if data is None:
            return {"student_id": student_id_valid, "progress": None}
        return data

    return _invoke(operation)


def update_student_mastery(
    student_id: str,
    topic: str,
    current_mastery: float,
    mastery_status: str,
) -> dict[str, Any]:
    """Persist a validated mastery value and status for an existing topic."""
    def operation() -> dict[str, Any]:
        payload = _validate(
            MasteryUpdateInput,
            {
                "student_id": student_id,
                "topic": topic,
                "current_mastery": current_mastery,
                "mastery_status": mastery_status,
            },
        )
        service = get_persistence_service()
        progress = service.get_student_progress(payload.student_id, payload.topic)
        if progress is None:
            raise ValueError("Progress record was not found.")
        if payload.current_mastery >= progress["target_mastery"]:
            if payload.mastery_status != MasteryStatus.MASTERED.value:
                raise ValueError("Mastery at or above target must use MASTERED status.")
        elif payload.mastery_status == MasteryStatus.MASTERED.value:
            raise ValueError("MASTERED status requires reaching the target mastery.")
        if (
            payload.mastery_status == MasteryStatus.NEEDS_TEACHER.value
            and progress["attempts"] < MAX_LEARNING_ATTEMPTS
        ):
            raise ValueError("NEEDS_TEACHER requires reaching the configured attempt cap.")
        updated = service.update_student_mastery(
            payload.student_id,
            payload.topic,
            payload.current_mastery,
            payload.mastery_status,
        )
        if updated is None:
            raise ValueError("Progress record was not found.")
        return {"progress": updated, "persisted": True}

    return _invoke(operation)


def save_assessment_result(
    student_id: str,
    topic: str,
    attempt_number: int,
    questions: list[dict[str, Any]],
    student_answers: dict[str, str],
    score_percentage: float,
    correct_answers: int,
    feedback: str,
    identified_weaknesses: list[str],
    teaching_strategy: str,
    assessment_status: str,
) -> dict[str, Any]:
    """Append one completed attempt without exposing private answer keys."""
    def operation() -> dict[str, Any]:
        payload = _validate(
            AssessmentSaveInput,
            {
                "student_id": student_id,
                "topic": topic,
                "attempt_number": attempt_number,
                "questions": questions,
                "student_answers": student_answers,
                "score_percentage": score_percentage,
                "correct_answers": correct_answers,
                "feedback": feedback,
                "identified_weaknesses": identified_weaknesses,
                "teaching_strategy": teaching_strategy,
                "assessment_status": assessment_status,
            },
        )
        if payload.correct_answers > len(payload.questions):
            raise ValueError("correct_answers cannot exceed the number of questions.")
        expected_score = round(
            payload.correct_answers / len(payload.questions) * 100, 1
        )
        if abs(payload.score_percentage - expected_score) > 0.1:
            raise ValueError("score_percentage does not match correct_answers.")
        saved = get_persistence_service().save_assessment_result(
            **payload.model_dump()
        )
        return {
            "assessment_id": saved["assessment_id"],
            "attempt_number": saved["attempt_number"],
            "score_percentage": saved["score_percentage"],
            "created": saved["created"],
            "attempts": saved["attempts"],
        }

    return _invoke(operation)


def get_learning_plan(
    student_id: str,
    topic: str | None = None,
) -> dict[str, Any]:
    """Retrieve the latest plan for a student, optionally filtered by topic."""
    def operation() -> dict[str, Any]:
        student_id_valid = _validate(StudentIdInput, {"student_id": student_id}).student_id
        service = get_persistence_service()
        if service.get_student_profile(student_id_valid) is None:
            raise ValueError("Student record was not found.")
        plan = service.get_learning_plan(student_id_valid, topic)
        if plan is None:
            return {"student_id": student_id_valid, "learning_plan": None}
        return plan

    return _invoke(operation)


def update_learning_plan(
    student_id: str,
    topic: str,
    learning_objectives: list[str] | None = None,
    knowledge_gaps: list[str] | None = None,
    learning_steps: list[dict[str, Any]] | None = None,
    target_mastery: int | None = None,
    plan_status: str | None = None,
) -> dict[str, Any]:
    """Update explicitly supplied fields on the latest matching learning plan."""
    def operation() -> dict[str, Any]:
        payload = _validate(
            PlanUpdateInput,
            {
                "student_id": student_id,
                "topic": topic,
                "learning_objectives": learning_objectives,
                "knowledge_gaps": knowledge_gaps,
                "learning_steps": learning_steps,
                "target_mastery": target_mastery,
                "plan_status": plan_status,
            },
        )
        changes = payload.model_dump(
            exclude={"student_id", "topic"},
            exclude_none=True,
        )
        if not changes:
            raise ValueError("Provide at least one learning plan field to update.")
        updated = get_persistence_service().update_learning_plan(
            payload.student_id, payload.topic, changes
        )
        if updated is None:
            raise ValueError("Learning plan was not found.")
        return updated

    return _invoke(operation)


def get_student_history(
    student_id: str,
    topic: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    """Retrieve redacted assessment history and scores for a student."""
    def operation() -> dict[str, Any]:
        payload = _validate(
            HistoryInput, {"student_id": student_id, "topic": topic, "limit": limit}
        )
        service = get_persistence_service()
        if service.get_student_profile(payload.student_id) is None:
            raise ValueError("Student record was not found.")
        history = service.get_student_history(
            payload.student_id, payload.topic, payload.limit
        )
        return {"student_id": payload.student_id, "assessments": history}

    return _invoke(operation)


def create_teacher_escalation(
    teacher_id: str,
    student_id: str,
    topic: str,
    reason: str,
    total_attempts: int,
    previous_strategies: list[str],
    latest_score: float,
    previous_scores: list[float] | None = None,
    target_mastery: int | None = None,
    current_mastery: float | None = None,
) -> dict[str, Any]:
    """Authorized teacher operation to create/reuse an escalation."""
    def operation() -> dict[str, Any]:
        payload = _validate(
            EscalationCreateInput,
            {
                "student_id": student_id,
                "topic": topic,
                "teacher_id": teacher_id,
                "reason": reason,
                "total_attempts": total_attempts,
                "previous_strategies": previous_strategies,
                "latest_score": latest_score,
                "previous_scores": previous_scores or [],
                "target_mastery": target_mastery,
                "current_mastery": current_mastery,
            },
        )
        require_teacher_access(payload.teacher_id)
        result = get_persistence_service().create_teacher_escalation(
            **payload.model_dump(exclude={"teacher_id"})
        )
        return {
            "escalation_id": result["escalation_id"],
            "escalation_status": result["escalation_status"],
            "reused_existing": not result["created"],
        }

    return _invoke(operation)


def get_teacher_escalations(
    teacher_id: str,
    student_id: str | None = None,
    escalation_status: Literal["OPEN", "IN_PROGRESS", "RESOLVED"] | None = None,
    topic: str | None = None,
    course: str | None = None,
) -> dict[str, Any]:
    """Authorized teacher report of escalation history and pending reviews."""
    def operation() -> dict[str, Any]:
        payload = _validate(
            EscalationListInput,
            {
                "teacher_id": teacher_id,
                "student_id": student_id,
                "escalation_status": escalation_status,
                "topic": topic,
                "course": course,
            },
        )
        require_teacher_access(payload.teacher_id)
        return {
            "escalations": get_persistence_service().get_teacher_escalations(
                payload.student_id,
                payload.escalation_status,
                payload.topic,
                payload.course,
            )
        }

    return _invoke(operation)


def get_topic_wise_progress(student_id: str) -> dict[str, Any]:
    """Get persisted progress, plan status, and gaps for every student topic."""
    def operation() -> dict[str, Any]:
        payload = _validate(StudentIdInput, {"student_id": student_id})
        return ProgressReportingService(get_persistence_service()).get_topic_progress(
            payload.student_id
        )

    return _invoke(operation)


def get_assessment_trends(
    student_id: str,
    topic: str | None = None,
) -> dict[str, Any]:
    """Get chronological assessment scores and deterministic score changes."""
    def operation() -> dict[str, Any]:
        payload = _validate(
            TrendInput, {"student_id": student_id, "topic": topic}
        )
        return ProgressReportingService(get_persistence_service()).get_assessment_trends(
            payload.student_id, payload.topic
        )

    return _invoke(operation)


def get_class_progress(
    teacher_id: str,
    course: str,
    academic_level: str | None = None,
) -> dict[str, Any]:
    """Authorized teacher report with course-level progress statistics."""
    def operation() -> dict[str, Any]:
        payload = _validate(
            ClassProgressInput,
            {
                "teacher_id": teacher_id,
                "course": course,
                "academic_level": academic_level,
            },
        )
        require_teacher_access(payload.teacher_id)
        return ProgressReportingService(get_persistence_service()).get_class_progress(
            payload.course, payload.academic_level
        )

    return _invoke(operation)


def get_teacher_student_report(
    teacher_id: str,
    student_id: str,
) -> dict[str, Any]:
    """Authorized teacher report for an individual student."""
    def operation() -> dict[str, Any]:
        payload = _validate(
            TeacherStudentInput,
            {"teacher_id": teacher_id, "student_id": student_id},
        )
        require_teacher_access(payload.teacher_id)
        return ProgressReportingService(get_persistence_service()).get_teacher_student_report(
            payload.student_id
        )

    return _invoke(operation)


def update_teacher_escalation(
    teacher_id: str,
    escalation_id: str,
    escalation_status: Literal["IN_PROGRESS", "RESOLVED"] | None = None,
    teacher_note: str | None = None,
    resolution_notes: str | None = None,
) -> dict[str, Any]:
    """Authorized teacher action to annotate or advance an escalation."""
    def operation() -> dict[str, Any]:
        payload = _validate(
            EscalationUpdateInput,
            {
                "teacher_id": teacher_id,
                "escalation_id": escalation_id,
                "escalation_status": escalation_status,
                "teacher_note": teacher_note,
                "resolution_notes": resolution_notes,
            },
        )
        require_teacher_access(payload.teacher_id)
        updated = get_persistence_service().update_teacher_escalation(
            payload.escalation_id,
            teacher_id=payload.teacher_id,
            status=payload.escalation_status,
            teacher_note=payload.teacher_note,
            resolution_notes=payload.resolution_notes,
        )
        if updated is None:
            raise ValueError("Teacher escalation was not found.")
        return updated

    return _invoke(operation)


MCP_TOOL_FUNCTIONS = [
    get_student_profile,
    get_student_progress,
    update_student_mastery,
    save_assessment_result,
    get_learning_plan,
    update_learning_plan,
    get_student_history,
    create_teacher_escalation,
    get_teacher_escalations,
    get_topic_wise_progress,
    get_class_progress,
    update_teacher_escalation,
    get_assessment_trends,
    get_teacher_student_report,
]
