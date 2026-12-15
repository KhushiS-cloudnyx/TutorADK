from database.repositories import (
    AssessmentRepository,
    DuplicateAssessmentError,
    EscalationRepository,
    LearningPlanRepository,
    ProgressRepository,
    StudentRepository,
)
from database.database import session_scope


def save_student(session, student_id="student-1"):
    return StudentRepository(session).create(
        student_id, "Maya", "Biology", "Grade 10"
    )


def test_student_repository_create_get_update_and_list(db_factory):
    with session_scope(db_factory) as session:
        repo = StudentRepository(session)
        student = repo.create("student-1", "Maya", "Biology", "Grade 10")
        assert repo.get(student.student_id).name == "Maya"
        assert repo.update("student-1", name="Maya Chen").name == "Maya Chen"
        assert [row.student_id for row in repo.list()] == ["student-1"]


def test_plan_repository_preserves_previous_plan_and_updates(db_factory):
    with session_scope(db_factory) as session:
        save_student(session)
        repo = LearningPlanRepository(session)
        fields = {
            "student_id": "student-1",
            "topic": "Photosynthesis",
            "learning_objectives": ["Explain photosynthesis"],
            "knowledge_gaps": ["chlorophyll"],
            "learning_steps": [{"title": "Review", "concept": "chlorophyll"}],
            "target_mastery": 80,
        }
        first = repo.save(**fields)
        second = repo.save(**fields)
        assert first.plan_status == "SUPERSEDED"
        assert repo.get("student-1", "Photosynthesis").plan_id == second.plan_id
        updated = repo.update(
            "student-1", "Photosynthesis", {"knowledge_gaps": ["light transfer"]}
        )
        assert updated.knowledge_gaps == ["light transfer"]


def test_progress_repository_retains_multiple_topics(db_factory):
    with session_scope(db_factory) as session:
        save_student(session)
        repo = ProgressRepository(session)
        repo.save("student-1", "Photosynthesis", current_mastery=30)
        repo.save("student-1", "Respiration", current_mastery=50)
        assert len(repo.list_for_student("student-1")) == 2
        assert repo.update_mastery("student-1", "Photosynthesis", 70, "IN_REMEDIATION").current_mastery == 70


def test_assessment_history_preserves_attempts_and_prevents_duplicates(db_factory):
    common = {
        "student_id": "student-1",
        "topic": "Photosynthesis",
        "questions": [{"question": "Q1"}],
        "student_answers": {"q1": "A"},
        "correct_answers": 1,
        "identified_weaknesses": [],
        "feedback": "Good.",
        "teaching_strategy": "STANDARD_EXPLANATION",
        "assessment_status": "IN_PROGRESS",
    }
    with session_scope(db_factory) as session:
        save_student(session)
        repo = AssessmentRepository(session)
        first, created = repo.save(attempt_number=1, score_percentage=100, **common)
        assert created
        same, created = repo.save(attempt_number=1, score_percentage=100, **common)
        assert same.assessment_id == first.assessment_id and not created
        try:
            repo.save(attempt_number=1, score_percentage=0, **common)
        except DuplicateAssessmentError:
            pass
        else:
            raise AssertionError("Conflicting duplicate attempt was accepted")
        repo.save(attempt_number=2, score_percentage=50, **common)
        assert len(repo.attempts("student-1", "Photosynthesis")) == 2


def test_escalations_reuse_only_open_records(db_factory):
    with session_scope(db_factory) as session:
        save_student(session)
        repo = EscalationRepository(session)
        fields = {
            "student_id": "student-1",
            "topic": "Photosynthesis",
            "reason": "Attempt cap reached",
            "total_attempts": 4,
            "previous_strategies": ["WORKED_EXAMPLE"],
            "latest_score": 50,
        }
        first, created = repo.create_or_reuse(**fields)
        reused, created_again = repo.create_or_reuse(**fields)
        assert created and not created_again
        assert reused.escalation_id == first.escalation_id
        repo.update(
            first.escalation_id,
            teacher_id="teacher-1",
            status="IN_PROGRESS",
            teacher_note="Teacher review started.",
        )
        repo.update(
            first.escalation_id,
            teacher_id="teacher-1",
            status="RESOLVED",
            resolution_notes="Student will retry after guided practice.",
        )
        replacement, created_new = repo.create_or_reuse(**fields)
        assert created_new and replacement.escalation_id != first.escalation_id
