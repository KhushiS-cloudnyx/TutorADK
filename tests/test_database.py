import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from database.database import session_scope
from database.models import Student, StudentProgress
from database.repositories import StudentRepository
from models.student_profile import StudentProfile


def test_database_initializes_and_enables_foreign_keys(db_engine):
    with Session(db_engine) as session:
        assert session.scalar(select(StudentProgress).limit(1)) is None
        assert session.connection().exec_driver_sql("PRAGMA foreign_keys").scalar() == 1


def test_student_create_retrieve_and_updates(persistence_service):
    persistence_service.save_student_profile(
        StudentProfile(
            student_id="student-1",
            student_name="Maya",
            course_name="Biology",
            grade="Grade 10",
            current_topic="Photosynthesis",
            learning_objective="Explain photosynthesis.",
            )
    )
    profile = persistence_service.get_student_profile("student-1")
    assert profile["name"] == "Maya"
    assert profile["course"] == "Biology"
    assert persistence_service.update_student("student-1", name="Maya Chen")["name"] == "Maya Chen"


def test_foreign_keys_and_checks_reject_invalid_rows(db_factory):
    with pytest.raises(IntegrityError):
        with session_scope(db_factory) as session:
            session.add(
                StudentProgress(
                    student_id="missing",
                    current_topic="Topic",
                    target_mastery=80,
                    current_mastery=0,
                    diagnostic_score=0,
                    attempts=0,
                    pacing_status="ON_SCHEDULE",
                    mastery_status="NOT_STARTED",
                )
            )

    with pytest.raises(IntegrityError):
        with session_scope(db_factory) as session:
            session.add(
                Student(
                    student_id="invalid",
                    name="Invalid",
                    course="Course",
                    grade="Grade",
                )
            )
            session.flush()
            session.add(
                StudentProgress(
                    student_id="invalid",
                    current_topic="Topic",
                    target_mastery=101,
                    current_mastery=0,
                    diagnostic_score=0,
                    attempts=0,
                    pacing_status="ON_SCHEDULE",
                    mastery_status="NOT_STARTED",
                )
            )


def test_student_relationships_keep_multiple_topic_progress(db_factory):
    with session_scope(db_factory) as session:
        StudentRepository(session).create("student-1", "Maya", "Biology", "Grade 10")
        for topic in ["Photosynthesis", "Cellular respiration"]:
            session.add(
                StudentProgress(
                    student_id="student-1",
                    current_topic=topic,
                    target_mastery=80,
                    current_mastery=20,
                    diagnostic_score=15,
                    attempts=0,
                    pacing_status="ON_SCHEDULE",
                    mastery_status="IN_PROGRESS",
                )
            )
    with Session(db_factory.kw["bind"]) as session:
        assert len(session.get(Student, "student-1").progress_records) == 2
