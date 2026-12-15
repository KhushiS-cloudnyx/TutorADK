"""Use-case persistence boundary for learning workflows and MCP tools."""

from typing import Any

from sqlalchemy.orm import Session, sessionmaker

from config.learning_config import (
    MAX_LEARNING_ATTEMPTS,
    MasteryStatus,
)
from database.database import SessionLocal, session_scope
from database.models import AssessmentHistory
from database.repositories import (
    AssessmentRepository,
    DuplicateAssessmentError,
    EscalationRepository,
    LearningPlanRepository,
    ProgressRepository,
    StudentRepository,
)
from models.curriculum import CurriculumPlan
from models.student_profile import StudentProfile


def _record_data(record: Any) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for column in record.__table__.columns:
        value = getattr(record, column.name)
        result[column.name] = value.isoformat() if hasattr(value, "isoformat") else value
    return result


def _student_progress_data(record: Any) -> dict[str, Any]:
    return _record_data(record)


def _assessment_data(
    record: AssessmentHistory,
    redact_answer_key: bool = True,
) -> dict[str, Any]:
    data = _record_data(record)
    if redact_answer_key:
        data["questions"] = [
            {key: value for key, value in item.items() if key != "expected_answer"}
            for item in record.questions
        ]
    return data


class PersistenceService:
    """Coordinates repositories inside explicit commit/rollback transactions."""

    def __init__(self, factory: sessionmaker[Session] | None = None):
        self.factory = factory or SessionLocal

    def save_student_profile(self, profile: StudentProfile) -> dict[str, Any]:
        with session_scope(self.factory) as session:
            student = StudentRepository(session).create(
                profile.student_id,
                profile.student_name,
                profile.course_name,
                profile.grade,
            )
            return _record_data(student)

    def get_student_profile(self, student_id: str) -> dict[str, Any] | None:
        with session_scope(self.factory) as session:
            return StudentRepository(session).get_profile(student_id)

    def update_student(
        self,
        student_id: str,
        *,
        name: str | None = None,
        course: str | None = None,
        grade: str | None = None,
    ) -> dict[str, Any] | None:
        with session_scope(self.factory) as session:
            record = StudentRepository(session).update(
                student_id, name=name, course=course, grade=grade
            )
            return _record_data(record) if record else None

    def list_students(self, limit: int = 100) -> list[dict[str, Any]]:
        with session_scope(self.factory) as session:
            return [
                _record_data(row)
                for row in StudentRepository(session).list(limit)
            ]

    def list_students_by_course(
        self, course: str, grade: str | None = None
    ) -> list[dict[str, Any]]:
        with session_scope(self.factory) as session:
            return [
                _record_data(row)
                for row in StudentRepository(session).list_by_course(course, grade)
            ]

    def save_learning_plan(
        self,
        plan: CurriculumPlan,
        diagnostic_score: float | None = None,
    ) -> dict[str, Any]:
        with session_scope(self.factory) as session:
            if StudentRepository(session).get(plan.student_id) is None:
                raise ValueError("Student must be saved before the learning plan.")
            record = LearningPlanRepository(session).save(
                student_id=plan.student_id,
                topic=plan.current_topic,
                learning_objectives=[plan.learning_objective],
                knowledge_gaps=plan.identified_knowledge_gaps,
                learning_steps=[
                    step.model_dump(mode="json")
                    for step in plan.planned_learning_steps
                ],
                target_mastery=plan.target_mastery,
            )
            progress_repo = ProgressRepository(session)
            existing = progress_repo.get(plan.student_id, plan.current_topic)
            progress_repo.save(
                plan.student_id,
                plan.current_topic,
                target_mastery=plan.target_mastery,
                current_mastery=existing.current_mastery if existing else 0,
                diagnostic_score=(
                    diagnostic_score
                    if diagnostic_score is not None
                    else (
                        existing.diagnostic_score
                        if existing
                        else plan.diagnostic_score
                    )
                ),
                attempts=existing.attempts if existing else 0,
                pacing_status=existing.pacing_status if existing else "ON_SCHEDULE",
                mastery_status=(
                    existing.mastery_status if existing else "IN_PROGRESS"
                ),
                current_teaching_strategy=(
                    existing.current_teaching_strategy
                    if existing
                    else plan.recommended_strategy
                ),
                next_action=plan.next_planned_action,
            )
            return _record_data(record)

    def record_diagnostic_score(
        self,
        profile: StudentProfile,
        diagnostic_score: float,
    ) -> dict[str, Any]:
        with session_scope(self.factory) as session:
            if StudentRepository(session).get(profile.student_id) is None:
                raise ValueError("Student must be saved before diagnostic results.")
            repo = ProgressRepository(session)
            existing = repo.get(profile.student_id, profile.current_topic)
            record = repo.save(
                profile.student_id,
                profile.current_topic,
                target_mastery=profile.target_mastery,
                current_mastery=existing.current_mastery if existing else 0,
                diagnostic_score=diagnostic_score,
                attempts=existing.attempts if existing else 0,
                pacing_status=existing.pacing_status if existing else "ON_SCHEDULE",
                mastery_status=existing.mastery_status if existing else "NOT_STARTED",
                current_teaching_strategy=(
                    existing.current_teaching_strategy if existing else None
                ),
                next_action=existing.next_action if existing else None,
            )
            return _student_progress_data(record)

    def get_learning_plan(
        self, student_id: str, topic: str | None = None
    ) -> dict[str, Any] | None:
        with session_scope(self.factory) as session:
            record = LearningPlanRepository(session).get(student_id, topic)
            return _record_data(record) if record else None

    def list_active_learning_plans(self, student_id: str) -> list[dict[str, Any]]:
        with session_scope(self.factory) as session:
            return [
                _record_data(row)
                for row in LearningPlanRepository(session).list_active(student_id)
            ]

    def update_learning_plan(
        self, student_id: str, topic: str, fields: dict[str, Any]
    ) -> dict[str, Any] | None:
        with session_scope(self.factory) as session:
            record = LearningPlanRepository(session).update(student_id, topic, fields)
            return _record_data(record) if record else None

    def get_student_progress(
        self, student_id: str, topic: str | None = None
    ) -> dict[str, Any] | None:
        with session_scope(self.factory) as session:
            record = ProgressRepository(session).get(student_id, topic)
            return _student_progress_data(record) if record else None

    def get_progress_by_topic(self, student_id: str) -> list[dict[str, Any]]:
        with session_scope(self.factory) as session:
            return [
                _student_progress_data(row)
                for row in ProgressRepository(session).list_for_student(student_id)
            ]

    def save_progress(self, student_id: str, topic: str, **fields: Any) -> dict[str, Any]:
        with session_scope(self.factory) as session:
            if StudentRepository(session).get(student_id) is None:
                raise ValueError("Student does not exist.")
            record = ProgressRepository(session).save(student_id, topic, **fields)
            return _student_progress_data(record)

    def update_student_mastery(
        self,
        student_id: str,
        topic: str,
        current_mastery: float,
        mastery_status: str,
    ) -> dict[str, Any] | None:
        with session_scope(self.factory) as session:
            record = ProgressRepository(session).update_mastery(
                student_id, topic, current_mastery, mastery_status
            )
            return _student_progress_data(record) if record else None

    def update_progress_teaching(
        self,
        student_id: str,
        topic: str,
        *,
        strategy: str | None = None,
        next_action: str | None = None,
    ) -> dict[str, Any] | None:
        with session_scope(self.factory) as session:
            record = ProgressRepository(session).update_teaching(
                student_id, topic, strategy=strategy, next_action=next_action
            )
            return _student_progress_data(record) if record else None

    def save_assessment_result(
        self,
        *,
        student_id: str,
        topic: str,
        attempt_number: int,
        questions: list[dict[str, Any]],
        student_answers: dict[str, str],
        correct_answers: int,
        score_percentage: float,
        identified_weaknesses: list[str],
        feedback: str,
        teaching_strategy: str,
        assessment_status: str,
    ) -> dict[str, Any]:
        with session_scope(self.factory) as session:
            if StudentRepository(session).get(student_id) is None:
                raise ValueError("Student does not exist.")
            record, created = AssessmentRepository(session).save(
                student_id=student_id,
                topic=topic,
                attempt_number=attempt_number,
                questions=questions,
                student_answers=student_answers,
                correct_answers=correct_answers,
                score_percentage=score_percentage,
                identified_weaknesses=identified_weaknesses,
                feedback=feedback,
                teaching_strategy=teaching_strategy,
                assessment_status=assessment_status,
            )
            progress = ProgressRepository(session).get(student_id, topic)
            if progress is not None and created:
                progress.attempts = max(progress.attempts, attempt_number)
                progress.current_mastery = score_percentage
            return {
                **_assessment_data(record, redact_answer_key=True),
                "created": created,
                "attempts": progress.attempts if progress else attempt_number,
            }

    def complete_assessment(
        self,
        *,
        student_id: str,
        topic: str,
        attempt_number: int,
        questions: list[dict[str, Any]],
        student_answers: dict[str, str],
        correct_answers: int,
        score_percentage: float,
        identified_weaknesses: list[str],
        feedback: str,
        teaching_strategy: str,
        mastery_status: str,
        target_mastery: int,
        next_action: str,
        pacing_status: str = "ON_SCHEDULE",
    ) -> dict[str, Any]:
        """Persist the attempt and progress transition atomically."""
        if mastery_status not in {
            MasteryStatus.MASTERED.value,
            MasteryStatus.IN_REMEDIATION.value,
            MasteryStatus.NEEDS_TEACHER.value,
        }:
            raise ValueError("Unsupported assessment mastery status.")
        if not 0 <= score_percentage <= 100:
            raise ValueError("Assessment score must be between 0 and 100.")
        if mastery_status == MasteryStatus.MASTERED.value and score_percentage < target_mastery:
            raise ValueError("MASTERED requires reaching the persisted target.")
        if mastery_status == MasteryStatus.IN_REMEDIATION.value and score_percentage >= target_mastery:
            raise ValueError("IN_REMEDIATION requires a score below target mastery.")
        if mastery_status == MasteryStatus.NEEDS_TEACHER.value and (
            score_percentage >= target_mastery
            or attempt_number < MAX_LEARNING_ATTEMPTS
        ):
            raise ValueError(
                "NEEDS_TEACHER requires a below-target score at the configured attempt cap."
            )
        with session_scope(self.factory) as session:
            if StudentRepository(session).get(student_id) is None:
                raise ValueError("Student does not exist.")
            progress_repo = ProgressRepository(session)
            existing_progress = progress_repo.get(student_id, topic)
            if existing_progress is None:
                raise ValueError("Student progress must be initialized from a learning plan.")
            if target_mastery != existing_progress.target_mastery:
                raise ValueError("Target mastery does not match the persisted learning plan.")
            if attempt_number != existing_progress.attempts + 1:
                raise ValueError("Assessment attempt number is not sequential.")
            assessment, created = AssessmentRepository(session).save(
                student_id=student_id,
                topic=topic,
                attempt_number=attempt_number,
                questions=questions,
                student_answers=student_answers,
                correct_answers=correct_answers,
                score_percentage=score_percentage,
                identified_weaknesses=identified_weaknesses,
                feedback=feedback,
                teaching_strategy=teaching_strategy,
                assessment_status=mastery_status,
            )
            if not created:
                raise DuplicateAssessmentError("Assessment attempt was already persisted.")
            progress = progress_repo.save(
                student_id,
                topic,
                target_mastery=target_mastery,
                current_mastery=score_percentage,
                diagnostic_score=existing_progress.diagnostic_score,
                attempts=attempt_number,
                pacing_status=pacing_status,
                mastery_status=mastery_status,
                current_teaching_strategy=teaching_strategy,
                next_action=next_action,
            )
            plan_repo = LearningPlanRepository(session)
            if mastery_status == MasteryStatus.MASTERED.value:
                plan_repo.update(student_id, topic, {"plan_status": "COMPLETED"})
            elif mastery_status == MasteryStatus.NEEDS_TEACHER.value:
                plan_repo.update(student_id, topic, {"plan_status": "PAUSED"})
                previous = AssessmentRepository(session).attempts(student_id, topic)
                EscalationRepository(session).create_or_reuse(
                    student_id=student_id,
                    topic=topic,
                    reason="Mastery target was not reached within the allowed attempts.",
                    total_attempts=attempt_number,
                    previous_strategies=[
                        item.teaching_strategy for item in previous
                    ],
                    previous_scores=[
                        item.score_percentage for item in previous[:-1]
                    ],
                    latest_score=score_percentage,
                    target_mastery=target_mastery,
                    current_mastery=score_percentage,
                )
            return {
                "assessment": _assessment_data(assessment, redact_answer_key=True),
                "progress": _student_progress_data(progress),
            }

    def get_student_history(
        self,
        student_id: str,
        topic: str | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        with session_scope(self.factory) as session:
            return [
                _assessment_data(row, redact_answer_key=True)
                for row in AssessmentRepository(session).history(
                    student_id, topic, limit
                )
            ]

    def get_attempt_history(
        self, student_id: str, topic: str
    ) -> list[dict[str, Any]]:
        with session_scope(self.factory) as session:
            return [
                _assessment_data(row, redact_answer_key=True)
                for row in AssessmentRepository(session).attempts(student_id, topic)
            ]

    def create_teacher_escalation(
        self,
        *,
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
        with session_scope(self.factory) as session:
            if StudentRepository(session).get(student_id) is None:
                raise ValueError("Student does not exist.")
            record, created = EscalationRepository(session).create_or_reuse(
                student_id=student_id,
                topic=topic,
                reason=reason,
                total_attempts=total_attempts,
                previous_strategies=previous_strategies,
                previous_scores=previous_scores,
                latest_score=latest_score,
                target_mastery=target_mastery,
                current_mastery=current_mastery,
            )
            return {**_record_data(record), "created": created}

    def get_teacher_escalations(
        self,
        student_id: str | None = None,
        status: str | None = None,
        topic: str | None = None,
        course: str | None = None,
    ) -> list[dict[str, Any]]:
        with session_scope(self.factory) as session:
            return [
                self._escalation_record(session, row)
                for row in EscalationRepository(session).list(
                    student_id=student_id,
                    status=status,
                    topic=topic,
                    course=course,
                )
            ]

    def get_teacher_escalation(
        self, escalation_id: str
    ) -> dict[str, Any] | None:
        with session_scope(self.factory) as session:
            record = EscalationRepository(session).get(escalation_id)
            if record is None:
                return None
            return self._escalation_record(session, record)

    def update_teacher_escalation(
        self,
        escalation_id: str,
        *,
        teacher_id: str,
        status: str | None = None,
        teacher_note: str | None = None,
        resolution_notes: str | None = None,
    ) -> dict[str, Any] | None:
        with session_scope(self.factory) as session:
            record = EscalationRepository(session).update(
                escalation_id,
                teacher_id=teacher_id,
                status=status,
                teacher_note=teacher_note,
                resolution_notes=resolution_notes,
            )
            if record is None:
                return None
            return self._escalation_record(session, record)

    def get_student_learning_records(
        self, student_id: str
    ) -> dict[str, Any] | None:
        with session_scope(self.factory) as session:
            profile = StudentRepository(session).get_profile(student_id)
            if profile is None:
                return None
            return {
                "student": profile,
                "progress": [
                    _student_progress_data(row)
                    for row in ProgressRepository(session).list_for_student(student_id)
                ],
                "plans": [
                    _record_data(row)
                    for row in LearningPlanRepository(session).list_for_student(
                        student_id
                    )
                ],
                "assessments": [
                    _assessment_data(row, redact_answer_key=True)
                    for row in AssessmentRepository(session).history(
                        student_id, limit=100
                    )
                ],
                "escalations": [
                    {
                        **_record_data(row),
                        "student_name": row.student.name,
                        "course": row.student.course,
                    }
                    for row in EscalationRepository(session).list(
                        student_id=student_id
                    )
                ],
            }

    def get_course_learning_records(
        self, course: str, grade: str | None = None
    ) -> list[dict[str, Any]]:
        with session_scope(self.factory) as session:
            students = StudentRepository(session).list_by_course(course, grade)
            progress_repo = ProgressRepository(session)
            plan_repo = LearningPlanRepository(session)
            assessment_repo = AssessmentRepository(session)
            escalation_repo = EscalationRepository(session)
            records: list[dict[str, Any]] = []
            for student in students:
                student_id = student.student_id
                records.append(
                    {
                        "student": {
                            "student_id": student.student_id,
                            "name": student.name,
                            "course": student.course,
                            "grade": student.grade,
                        },
                        "progress": [
                            _student_progress_data(row)
                            for row in progress_repo.list_for_student(student_id)
                        ],
                        "plans": [
                            _record_data(row)
                            for row in plan_repo.list_for_student(student_id)
                        ],
                        "assessments": [
                            _assessment_data(row, redact_answer_key=True)
                            for row in assessment_repo.history(
                                student_id, limit=100
                            )
                        ],
                        "escalations": [
                            {
                                **_record_data(row),
                                "student_name": student.name,
                                "course": student.course,
                                "grade": student.grade,
                            }
                            for row in escalation_repo.list(student_id=student_id)
                        ],
                    }
                )
            return records

    @staticmethod
    def _escalation_record(session: Session, record: Any) -> dict[str, Any]:
        data = _record_data(record)
        data.update(
            student_name=record.student.name,
            course=record.student.course,
            grade=record.student.grade,
        )
        progress = ProgressRepository(session).get(record.student_id, record.topic)
        if progress is not None:
            data["target_mastery"] = (
                record.target_mastery
                if record.target_mastery is not None
                else progress.target_mastery
            )
            data["current_mastery"] = (
                record.current_mastery
                if record.current_mastery is not None
                else progress.current_mastery
            )
        return data

    def restore_student_context(self, student_id: str) -> dict[str, Any] | None:
        """Read latest durable records to resume after a new ADK session."""
        with session_scope(self.factory) as session:
            student = StudentRepository(session).get(student_id)
            if student is None:
                return None
            progress = ProgressRepository(session).get(student_id)
            plan = LearningPlanRepository(session).get(
                student_id, progress.current_topic if progress else None
            )
            if plan is None:
                return {
                    "student": StudentRepository(session).get_profile(student_id),
                    "progress": _student_progress_data(progress) if progress else None,
                    "learning_plan": None,
                }
            latest_assessments = AssessmentRepository(session).history(
                student_id, plan.topic, limit=1
            )
            return {
                "student": StudentRepository(session).get_profile(student_id),
                "progress": _student_progress_data(progress) if progress else None,
                "learning_plan": _record_data(plan),
                "latest_assessment": (
                    _assessment_data(latest_assessments[0], redact_answer_key=True)
                    if latest_assessments
                    else None
                ),
            }
