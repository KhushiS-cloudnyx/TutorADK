"""SQLAlchemy entities for durable learning records."""

from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from database.database import Base


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Student(Base):
    __tablename__ = "students"

    student_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    course: Mapped[str] = mapped_column(String(160), nullable=False)
    grade: Mapped[str] = mapped_column(String(80), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )

    progress_records: Mapped[list["StudentProgress"]] = relationship(
        back_populates="student", passive_deletes="all"
    )
    learning_plans: Mapped[list["LearningPlanRecord"]] = relationship(
        back_populates="student", passive_deletes="all"
    )
    assessments: Mapped[list["AssessmentHistory"]] = relationship(
        back_populates="student", passive_deletes="all"
    )
    escalations: Mapped[list["TeacherEscalation"]] = relationship(
        back_populates="student", passive_deletes="all"
    )


class StudentProgress(Base):
    __tablename__ = "student_progress"
    __table_args__ = (
        UniqueConstraint("student_id", "current_topic", name="uq_progress_student_topic"),
        CheckConstraint("target_mastery BETWEEN 1 AND 100", name="ck_progress_target"),
        CheckConstraint("current_mastery BETWEEN 0 AND 100", name="ck_progress_current"),
        CheckConstraint("diagnostic_score BETWEEN 0 AND 100", name="ck_progress_diagnostic"),
        CheckConstraint("attempts >= 0", name="ck_progress_attempts"),
        CheckConstraint(
            "mastery_status IN ('NOT_STARTED','IN_PROGRESS','IN_REMEDIATION','MASTERED','NEEDS_TEACHER')",
            name="ck_progress_status",
        ),
        CheckConstraint(
            "pacing_status IN ('ON_SCHEDULE','BEHIND_SCHEDULE','STUCK')",
            name="ck_progress_pacing",
        ),
        Index("ix_student_progress_student_topic", "student_id", "current_topic"),
    )

    progress_id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid4())
    )
    student_id: Mapped[str] = mapped_column(
        ForeignKey("students.student_id", ondelete="RESTRICT"), nullable=False
    )
    current_topic: Mapped[str] = mapped_column(String(200), nullable=False)
    target_mastery: Mapped[int] = mapped_column(Integer, nullable=False, default=80)
    current_mastery: Mapped[float] = mapped_column(nullable=False, default=0)
    diagnostic_score: Mapped[float] = mapped_column(nullable=False, default=0)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    pacing_status: Mapped[str] = mapped_column(String(30), nullable=False, default="ON_SCHEDULE")
    mastery_status: Mapped[str] = mapped_column(
        String(30), nullable=False, default="NOT_STARTED"
    )
    current_teaching_strategy: Mapped[str | None] = mapped_column(String(80))
    next_action: Mapped[str | None] = mapped_column(String(1000))
    last_updated: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )
    student: Mapped[Student] = relationship(back_populates="progress_records")


class LearningPlanRecord(Base):
    __tablename__ = "learning_plans"
    __table_args__ = (
        CheckConstraint("target_mastery BETWEEN 1 AND 100", name="ck_plan_target"),
        CheckConstraint(
            "plan_status IN ('ACTIVE','COMPLETED','SUPERSEDED','PAUSED')",
            name="ck_plan_status",
        ),
        Index("ix_learning_plans_student_topic_created", "student_id", "topic", "created_at"),
    )

    plan_id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid4())
    )
    student_id: Mapped[str] = mapped_column(
        ForeignKey("students.student_id", ondelete="RESTRICT"), nullable=False
    )
    topic: Mapped[str] = mapped_column(String(200), nullable=False)
    learning_objectives: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    knowledge_gaps: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    learning_steps: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False)
    target_mastery: Mapped[int] = mapped_column(Integer, nullable=False)
    plan_status: Mapped[str] = mapped_column(String(30), nullable=False, default="ACTIVE")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )
    student: Mapped[Student] = relationship(back_populates="learning_plans")


class AssessmentHistory(Base):
    __tablename__ = "assessment_history"
    __table_args__ = (
        UniqueConstraint(
            "student_id", "topic", "attempt_number", name="uq_assessment_student_topic_attempt"
        ),
        CheckConstraint("attempt_number >= 1", name="ck_assessment_attempt"),
        CheckConstraint("correct_answers >= 0", name="ck_assessment_correct"),
        CheckConstraint("score_percentage BETWEEN 0 AND 100", name="ck_assessment_score"),
        Index("ix_assessment_student_topic_created", "student_id", "topic", "created_at"),
    )

    assessment_id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid4())
    )
    student_id: Mapped[str] = mapped_column(
        ForeignKey("students.student_id", ondelete="RESTRICT"), nullable=False
    )
    topic: Mapped[str] = mapped_column(String(200), nullable=False)
    attempt_number: Mapped[int] = mapped_column(Integer, nullable=False)
    questions: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False)
    student_answers: Mapped[dict[str, str]] = mapped_column(JSON, nullable=False)
    correct_answers: Mapped[int] = mapped_column(Integer, nullable=False)
    score_percentage: Mapped[float] = mapped_column(nullable=False)
    identified_weaknesses: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    feedback: Mapped[str] = mapped_column(Text, nullable=False)
    teaching_strategy: Mapped[str] = mapped_column(String(80), nullable=False)
    assessment_status: Mapped[str] = mapped_column(String(40), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    student: Mapped[Student] = relationship(back_populates="assessments")


class TeacherEscalation(Base):
    __tablename__ = "teacher_escalations"
    __table_args__ = (
        CheckConstraint("total_attempts >= 1", name="ck_escalation_attempts"),
        CheckConstraint("latest_score BETWEEN 0 AND 100", name="ck_escalation_score"),
        CheckConstraint(
            "escalation_status IN ('OPEN','IN_PROGRESS','RESOLVED')",
            name="ck_escalation_status",
        ),
        Index(
            "uq_escalation_unresolved_student_topic",
            "student_id",
            "topic",
            unique=True,
            sqlite_where=text("escalation_status IN ('OPEN','IN_PROGRESS')"),
            postgresql_where=text("escalation_status IN ('OPEN','IN_PROGRESS')"),
        ),
        Index("ix_escalation_status_student", "escalation_status", "student_id"),
    )

    escalation_id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid4())
    )
    student_id: Mapped[str] = mapped_column(
        ForeignKey("students.student_id", ondelete="RESTRICT"), nullable=False
    )
    topic: Mapped[str] = mapped_column(String(200), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    total_attempts: Mapped[int] = mapped_column(Integer, nullable=False)
    previous_strategies: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    previous_scores: Mapped[list[float]] = mapped_column(
        JSON, nullable=False, default=list, server_default=text("'[]'")
    )
    latest_score: Mapped[float] = mapped_column(nullable=False)
    target_mastery: Mapped[int | None] = mapped_column(Integer)
    current_mastery: Mapped[float | None] = mapped_column()
    escalation_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="OPEN"
    )
    teacher_notes: Mapped[str] = mapped_column(
        Text, nullable=False, default="", server_default=""
    )
    resolution_notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    student: Mapped[Student] = relationship(back_populates="escalations")
