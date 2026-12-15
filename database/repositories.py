"""Reusable SQLAlchemy repositories; callers own the transaction/session."""

from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from database.models import (
    AssessmentHistory,
    LearningPlanRecord,
    Student,
    StudentProgress,
    TeacherEscalation,
)


class DuplicateAssessmentError(ValueError):
    """Raised when an assessment attempt already exists with different data."""


class StudentRepository:
    def __init__(self, session: Session):
        self.session = session

    def create(self, student_id: str, name: str, course: str, grade: str) -> Student:
        student = self.get(student_id)
        if student is None:
            student = Student(
                student_id=student_id,
                name=name.strip(),
                course=course.strip(),
                grade=grade.strip(),
            )
            self.session.add(student)
            self.session.flush()
        else:
            student.name = name.strip()
            student.course = course.strip()
            student.grade = grade.strip()
            student.updated_at = datetime.now(timezone.utc)
        return student

    def get(self, student_id: str) -> Student | None:
        return self.session.get(Student, student_id)

    def get_profile(self, student_id: str) -> dict[str, Any] | None:
        student = self.get(student_id)
        if student is None:
            return None
        latest_progress = self.session.scalar(
            select(StudentProgress)
            .where(StudentProgress.student_id == student_id)
            .order_by(StudentProgress.last_updated.desc())
            .limit(1)
        )
        return {
            "student_id": student.student_id,
            "name": student.name,
            "course": student.course,
            "grade": student.grade,
            "current_topic": latest_progress.current_topic if latest_progress else None,
            "created_at": student.created_at.isoformat(),
            "updated_at": student.updated_at.isoformat(),
        }

    def update(
        self,
        student_id: str,
        *,
        name: str | None = None,
        course: str | None = None,
        grade: str | None = None,
    ) -> Student | None:
        student = self.get(student_id)
        if student is None:
            return None
        if name is not None:
            student.name = name.strip()
        if course is not None:
            student.course = course.strip()
        if grade is not None:
            student.grade = grade.strip()
        student.updated_at = datetime.now(timezone.utc)
        return student

    def list(self, limit: int = 100) -> list[Student]:
        return list(
            self.session.scalars(
                select(Student).order_by(Student.created_at.desc()).limit(limit)
            )
        )

    def list_by_course(
        self, course: str, grade: str | None = None
    ) -> list[Student]:
        query = select(Student).where(
            func.lower(Student.course) == course.strip().lower()
        )
        if grade:
            query = query.where(func.lower(Student.grade) == grade.strip().lower())
        return list(
            self.session.scalars(
                query.order_by(Student.name, Student.student_id)
            )
        )


class LearningPlanRepository:
    def __init__(self, session: Session):
        self.session = session

    def save(
        self,
        *,
        student_id: str,
        topic: str,
        learning_objectives: list[str],
        knowledge_gaps: list[str],
        learning_steps: list[dict[str, Any]],
        target_mastery: int,
        plan_status: str = "ACTIVE",
    ) -> LearningPlanRecord:
        active = self.session.scalars(
            select(LearningPlanRecord).where(
                LearningPlanRecord.student_id == student_id,
                LearningPlanRecord.topic == topic,
                LearningPlanRecord.plan_status == "ACTIVE",
            )
        )
        for prior in active:
            prior.plan_status = "SUPERSEDED"
        plan = LearningPlanRecord(
            plan_id=str(uuid4()),
            student_id=student_id,
            topic=topic,
            learning_objectives=learning_objectives,
            knowledge_gaps=knowledge_gaps,
            learning_steps=learning_steps,
            target_mastery=target_mastery,
            plan_status=plan_status,
        )
        self.session.add(plan)
        self.session.flush()
        return plan

    def get(
        self,
        student_id: str,
        topic: str | None = None,
    ) -> LearningPlanRecord | None:
        query = select(LearningPlanRecord).where(
            LearningPlanRecord.student_id == student_id
        )
        if topic:
            query = query.where(LearningPlanRecord.topic == topic)
        return self.session.scalar(
            query.order_by(LearningPlanRecord.created_at.desc()).limit(1)
        )

    def list_active(self, student_id: str) -> list[LearningPlanRecord]:
        return list(
            self.session.scalars(
                select(LearningPlanRecord)
                .where(
                    LearningPlanRecord.student_id == student_id,
                    LearningPlanRecord.plan_status == "ACTIVE",
                )
                .order_by(LearningPlanRecord.updated_at.desc())
            )
        )

    def list_for_student(self, student_id: str) -> list[LearningPlanRecord]:
        return list(
            self.session.scalars(
                select(LearningPlanRecord)
                .where(LearningPlanRecord.student_id == student_id)
                .order_by(LearningPlanRecord.created_at.desc())
            )
        )

    def update(
        self,
        student_id: str,
        topic: str,
        fields: dict[str, Any],
    ) -> LearningPlanRecord | None:
        plan = self.get(student_id, topic)
        if plan is None:
            return None
        allowed = {
            "learning_objectives",
            "knowledge_gaps",
            "learning_steps",
            "target_mastery",
            "plan_status",
        }
        unknown = set(fields) - allowed
        if unknown:
            raise ValueError(f"Unsupported learning plan fields: {sorted(unknown)}")
        for key, value in fields.items():
            setattr(plan, key, value)
        plan.updated_at = datetime.now(timezone.utc)
        return plan


class ProgressRepository:
    def __init__(self, session: Session):
        self.session = session

    def save(
        self,
        student_id: str,
        topic: str,
        *,
        target_mastery: int = 80,
        current_mastery: float = 0,
        diagnostic_score: float = 0,
        attempts: int = 0,
        pacing_status: str = "ON_SCHEDULE",
        mastery_status: str = "NOT_STARTED",
        current_teaching_strategy: str | None = None,
        next_action: str | None = None,
    ) -> StudentProgress:
        progress = self.get(student_id, topic)
        if progress is None:
            progress = StudentProgress(student_id=student_id, current_topic=topic)
            self.session.add(progress)
        for field, value in {
            "target_mastery": target_mastery,
            "current_mastery": current_mastery,
            "diagnostic_score": diagnostic_score,
            "attempts": attempts,
            "pacing_status": pacing_status,
            "mastery_status": mastery_status,
            "current_teaching_strategy": current_teaching_strategy,
            "next_action": next_action,
        }.items():
            setattr(progress, field, value)
        progress.last_updated = datetime.now(timezone.utc)
        self.session.flush()
        return progress

    def get(self, student_id: str, topic: str | None = None) -> StudentProgress | None:
        query = select(StudentProgress).where(StudentProgress.student_id == student_id)
        if topic:
            query = query.where(StudentProgress.current_topic == topic)
        return self.session.scalar(
            query.order_by(StudentProgress.last_updated.desc()).limit(1)
        )

    def list_for_student(self, student_id: str) -> list[StudentProgress]:
        return list(
            self.session.scalars(
                select(StudentProgress)
                .where(StudentProgress.student_id == student_id)
                .order_by(StudentProgress.last_updated.desc())
            )
        )

    def update_mastery(
        self, student_id: str, topic: str, current_mastery: float, mastery_status: str
    ) -> StudentProgress | None:
        progress = self.get(student_id, topic)
        if progress is None:
            return None
        progress.current_mastery = current_mastery
        progress.mastery_status = mastery_status
        progress.last_updated = datetime.now(timezone.utc)
        return progress

    def update_teaching(
        self,
        student_id: str,
        topic: str,
        *,
        strategy: str | None = None,
        next_action: str | None = None,
    ) -> StudentProgress | None:
        progress = self.get(student_id, topic)
        if progress is None:
            return None
        if strategy is not None:
            progress.current_teaching_strategy = strategy
        if next_action is not None:
            progress.next_action = next_action
        progress.last_updated = datetime.now(timezone.utc)
        return progress


class AssessmentRepository:
    def __init__(self, session: Session):
        self.session = session

    def save(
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
    ) -> tuple[AssessmentHistory, bool]:
        existing = self.session.scalar(
            select(AssessmentHistory).where(
                AssessmentHistory.student_id == student_id,
                AssessmentHistory.topic == topic,
                AssessmentHistory.attempt_number == attempt_number,
            )
        )
        data = {
            "questions": questions,
            "student_answers": student_answers,
            "correct_answers": correct_answers,
            "score_percentage": score_percentage,
            "identified_weaknesses": identified_weaknesses,
            "feedback": feedback,
            "teaching_strategy": teaching_strategy,
            "assessment_status": assessment_status,
        }
        if existing:
            if any(getattr(existing, field) != value for field, value in data.items()):
                raise DuplicateAssessmentError(
                    "This student/topic attempt already exists with different data."
                )
            return existing, False
        record = AssessmentHistory(
            assessment_id=str(uuid4()),
            student_id=student_id,
            topic=topic,
            attempt_number=attempt_number,
            **data,
        )
        self.session.add(record)
        self.session.flush()
        return record, True

    def history(
        self,
        student_id: str,
        topic: str | None = None,
        limit: int = 100,
    ) -> list[AssessmentHistory]:
        query = select(AssessmentHistory).where(
            AssessmentHistory.student_id == student_id
        )
        if topic:
            query = query.where(AssessmentHistory.topic == topic)
        return list(
            self.session.scalars(
                query.order_by(AssessmentHistory.created_at.desc()).limit(limit)
            )
        )

    def attempts(self, student_id: str, topic: str) -> list[AssessmentHistory]:
        return list(
            self.session.scalars(
                select(AssessmentHistory)
                .where(
                    AssessmentHistory.student_id == student_id,
                    AssessmentHistory.topic == topic,
                )
                .order_by(AssessmentHistory.attempt_number)
            )
        )

    def latest(self, student_id: str, topic: str | None = None) -> AssessmentHistory | None:
        query = select(AssessmentHistory).where(
            AssessmentHistory.student_id == student_id
        )
        if topic:
            query = query.where(AssessmentHistory.topic == topic)
        return self.session.scalar(
            query.order_by(AssessmentHistory.created_at.desc()).limit(1)
        )


class EscalationRepository:
    def __init__(self, session: Session):
        self.session = session

    def create_or_reuse(
        self,
        *,
        student_id: str,
        topic: str,
        reason: str,
        total_attempts: int,
        previous_strategies: list[str],
        previous_scores: list[float] | None = None,
        latest_score: float,
        target_mastery: int | None = None,
        current_mastery: float | None = None,
    ) -> tuple[TeacherEscalation, bool]:
        existing = self.session.scalar(
            select(TeacherEscalation).where(
                TeacherEscalation.student_id == student_id,
                TeacherEscalation.topic == topic,
                TeacherEscalation.escalation_status.in_(("OPEN", "IN_PROGRESS")),
            )
        )
        if existing:
            return existing, False
        escalation = TeacherEscalation(
            student_id=student_id,
            topic=topic,
            reason=reason,
            total_attempts=total_attempts,
            previous_strategies=previous_strategies,
            previous_scores=previous_scores or [],
            latest_score=latest_score,
            target_mastery=target_mastery,
            current_mastery=current_mastery,
            escalation_status="OPEN",
        )
        self.session.add(escalation)
        self.session.flush()
        return escalation, True

    def list(
        self,
        *,
        student_id: str | None = None,
        status: str | None = None,
        topic: str | None = None,
        course: str | None = None,
    ) -> list[TeacherEscalation]:
        query = select(TeacherEscalation)
        if course:
            query = query.join(Student)
        if student_id:
            query = query.where(TeacherEscalation.student_id == student_id)
        if status:
            query = query.where(TeacherEscalation.escalation_status == status)
        if topic:
            query = query.where(
                func.lower(TeacherEscalation.topic) == topic.strip().lower()
            )
        if course:
            query = query.where(func.lower(Student.course) == course.strip().lower())
        return list(
            self.session.scalars(query.order_by(TeacherEscalation.created_at.desc()))
        )

    def get(self, escalation_id: str) -> TeacherEscalation | None:
        return self.session.get(TeacherEscalation, escalation_id)

    def update(
        self,
        escalation_id: str,
        *,
        teacher_id: str,
        status: str | None = None,
        teacher_note: str | None = None,
        resolution_notes: str | None = None,
    ) -> TeacherEscalation | None:
        escalation = self.get(escalation_id)
        if escalation is None:
            return None
        if not any(
            (
                status,
                teacher_note and teacher_note.strip(),
                resolution_notes and resolution_notes.strip(),
            )
        ):
            raise ValueError("Provide a status change or teacher note.")
        current_status = escalation.escalation_status
        if current_status == "RESOLVED":
            raise ValueError("Resolved escalations are immutable.")
        if resolution_notes is not None and status != "RESOLVED":
            raise ValueError("Resolution notes can only be recorded when resolving.")
        if status is not None:
            allowed = {
                "OPEN": {"OPEN", "IN_PROGRESS"},
                "IN_PROGRESS": {"IN_PROGRESS", "RESOLVED"},
            }
            if status not in allowed.get(current_status, set()):
                raise ValueError(
                    f"Cannot transition escalation from {current_status} to {status}."
                )
            if status == "RESOLVED" and not (resolution_notes or "").strip():
                raise ValueError("Resolution notes are required to resolve an escalation.")
            escalation.escalation_status = status
        if teacher_note and teacher_note.strip():
            timestamp = datetime.now(timezone.utc).isoformat()
            entry = f"{timestamp} [{teacher_id}] {teacher_note.strip()}"
            escalation.teacher_notes = (
                f"{escalation.teacher_notes}\n{entry}".strip()
            )
        if resolution_notes is not None:
            escalation.resolution_notes = resolution_notes.strip()
        if escalation.escalation_status == "RESOLVED":
            escalation.resolved_at = datetime.now(timezone.utc)
        return escalation
