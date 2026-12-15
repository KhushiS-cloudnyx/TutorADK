import pytest
from sqlalchemy import inspect, text

from config.learning_config import (
    MAX_LEARNING_ATTEMPTS,
    MasteryStatus,
)
from database.database import initialize_database, make_engine
from database.seed_data import seed_database
from learning_mcp_server import tools
from models.curriculum import CurriculumPlan
from models.quiz import AssessmentResult
from models.student_profile import StudentProfile
from services.learning_state import (
    COMPLETED_ASSESSMENT_IDS_STATE_KEY,
    MASTERY_ATTEMPT_STATE_KEY,
    QUIZ_QUESTIONS_STATE_KEY,
    QUIZ_RESPONSES_STATE_KEY,
)
from services.mastery_service import MasteryService
from services.persistence_service import PersistenceService
from services.progress_reporting import (
    ProgressReportingService,
)
from teacher_reporting_agent.agent import (
    get_teacher_student_report,
    update_teacher_escalation,
)


@pytest.fixture(autouse=True)
def clear_mcp_service_override():
    yield
    tools.set_persistence_service(None)


def add_topic(
    persistence_service,
    *,
    student_id="student-1",
    name="Alex Rivera",
    course="Algebra II",
    grade="Grade 11",
    topic="Quadratic Equations",
    target=80,
    diagnostic=50,
    mastery=40,
    attempts=0,
    status="IN_PROGRESS",
    pacing="ON_SCHEDULE",
    gaps=None,
):
    profile = StudentProfile(
        student_id=student_id,
        student_name=name,
        course_name=course,
        grade=grade,
        current_topic=topic,
        learning_objective=f"Demonstrate mastery of {topic}.",
        target_mastery=target,
    )
    persistence_service.save_student_profile(profile)
    plan = CurriculumPlan(
        student_id=student_id,
        course_name=course,
        grade=grade,
        current_topic=topic,
        learning_objective=profile.learning_objective,
        diagnostic_score=diagnostic,
        identified_knowledge_gaps=gaps or ["factoring"],
        concepts_understood=[],
        target_mastery=target,
        recommended_strategy="Worked examples",
        planned_learning_steps=[
            {
                "title": f"Review {topic}",
                "description": "Work through a persisted example.",
                "concept": topic,
            }
        ],
        next_planned_action=f"Practice {topic}.",
    )
    persistence_service.save_learning_plan(plan, diagnostic)
    persistence_service.save_progress(
        student_id,
        topic,
        target_mastery=target,
        current_mastery=mastery,
        diagnostic_score=diagnostic,
        attempts=attempts,
        pacing_status=pacing,
        mastery_status=status,
        current_teaching_strategy="Worked examples",
        next_action=f"Practice {topic}.",
    )
    return profile


def add_assessment(persistence_service, student_id, topic, attempt, score, strategy):
    correct = round(score / 20)
    questions = [
        {
            "question_id": f"q{attempt}-{index}",
            "question": f"Question {index}",
            "expected_answer": "correct",
        }
        for index in range(5)
    ]
    answers = {
        question["question_id"]: "correct" if index < correct else "review"
        for index, question in enumerate(questions)
    }
    return persistence_service.save_assessment_result(
        student_id=student_id,
        topic=topic,
        attempt_number=attempt,
        questions=questions,
        student_answers=answers,
        correct_answers=correct,
        score_percentage=score,
        identified_weaknesses=["factoring"] if score < 80 else [],
        feedback=f"Attempt {attempt} feedback.",
        teaching_strategy=strategy,
        assessment_status="IN_REMEDIATION" if score < 80 else "MASTERED",
    )


def test_student_report_uses_persisted_records_and_redacts_teacher_data(
    persistence_service,
):
    add_topic(
        persistence_service,
        mastery=80,
        attempts=2,
        status="MASTERED",
        gaps=["factoring"],
    )
    add_assessment(
        persistence_service, "student-1", "Quadratic Equations", 1, 60, "Worked example"
    )
    add_assessment(
        persistence_service, "student-1", "Quadratic Equations", 2, 80, "Visual"
    )
    persistence_service.update_learning_plan(
        "student-1", "Quadratic Equations", {"plan_status": "COMPLETED"}
    )

    report = ProgressReportingService(persistence_service).get_student_report(
        "student-1"
    )
    assert report["name"] == "Alex Rivera"
    assert report["course"] == "Algebra II"
    assert report["diagnostic_score"] == 50
    assert report["target_mastery"] == 80
    assert report["current_mastery"] == 80
    assert report["attempts"] == 2
    assert report["mastery_status"] == "MASTERED"
    assert report["learning_plan_status"] == "COMPLETED"
    assert report["planned_learning_steps"] == [
        {
            "title": "Review Quadratic Equations",
            "description": "Work through a persisted example.",
            "concept": "Quadratic Equations",
        }
    ]
    assert report["recent_assessment_history"][0]["score_percentage"] == 80
    assert report["recent_assessment_history"][0]["score_change"] == 20
    assert report["allowed_to_advance"] is True
    assert "teacher_notes" not in str(report)
    assert "expected_answer" not in str(report)


def test_topic_report_includes_all_assigned_topics_and_plan_only_topics(
    persistence_service,
):
    add_topic(persistence_service, topic="Linear Equations", status="MASTERED")
    add_topic(
        persistence_service,
        topic="Quadratic Equations",
        status="IN_REMEDIATION",
        pacing="BEHIND_SCHEDULE",
    )
    profile = StudentProfile(
        student_id="student-1",
        student_name="Alex Rivera",
        course_name="Algebra II",
        grade="Grade 11",
        current_topic="Polynomials",
        learning_objective="Study polynomials.",
    )
    plan = CurriculumPlan(
        student_id=profile.student_id,
        course_name=profile.course_name,
        grade=profile.grade,
        current_topic=profile.current_topic,
        learning_objective=profile.learning_objective,
        diagnostic_score=0,
        identified_knowledge_gaps=["polynomial division"],
        concepts_understood=[],
        target_mastery=80,
        recommended_strategy="Practice",
        planned_learning_steps=[
            {"title": "Start", "description": "Begin", "concept": "Polynomials"}
        ],
        next_planned_action="Start polynomials.",
    )
    persistence_service.save_learning_plan(plan, 0)
    report = ProgressReportingService(persistence_service).get_topic_progress(
        "student-1"
    )
    by_topic = {item["topic"]: item for item in report["topics"]}
    assert set(by_topic) == {
        "Linear Equations",
        "Quadratic Equations",
        "Polynomials",
    }
    assert by_topic["Polynomials"]["mastery_status"] == "NOT_STARTED"
    assert by_topic["Quadratic Equations"]["pacing_status"] == "BEHIND_SCHEDULE"


def test_assessment_trends_calculate_changes_per_topic(persistence_service):
    add_topic(persistence_service)
    add_assessment(
        persistence_service, "student-1", "Quadratic Equations", 1, 40, "Example"
    )
    add_assessment(
        persistence_service, "student-1", "Quadratic Equations", 2, 80, "Diagram"
    )
    add_assessment(
        persistence_service, "student-1", "Quadratic Equations", 3, 60, "Analogy"
    )
    trends = ProgressReportingService(persistence_service).get_assessment_trends(
        "student-1", "Quadratic Equations"
    )["assessments"]
    assert [item["score_change"] for item in trends] == [None, 40, -20]
    assert [item["performance_change"] for item in trends] == [
        "first_attempt",
        "improved",
        "declined",
    ]
    assert [item["teaching_strategy"] for item in trends] == [
        "Example",
        "Diagram",
        "Analogy",
    ]


def test_student_report_handles_missing_student_and_empty_history(
    persistence_service,
):
    reporting = ProgressReportingService(persistence_service)
    with pytest.raises(ValueError, match="not found"):
        reporting.get_student_report("missing-student")
    add_topic(persistence_service)
    report = reporting.get_student_report("student-1")
    assert report["recent_assessment_history"] == []


def test_recommendation_never_advances_before_persisted_mastery(
    persistence_service,
):
    add_topic(
        persistence_service,
        mastery=79,
        target=80,
        status="IN_REMEDIATION",
    )
    report = ProgressReportingService(persistence_service).get_student_report(
        "student-1"
    )
    assert report["allowed_to_advance"] is False
    assert report["next_action"] == "Practice Quadratic Equations."


def test_seeded_class_report_filters_course_and_calculates_averages(
    persistence_service,
):
    seed_database(persistence_service.factory)
    reporting = ProgressReportingService(persistence_service)
    algebra = reporting.get_class_progress("Algebra II")
    assert algebra["total_students"] == 2
    assert algebra["average_mastery"] == 66
    assert algebra["students_mastered"] == 1
    assert algebra["students_requiring_intervention"] == 1
    assert len(algebra["unresolved_escalations"]) == 1
    assert {item["student_name"] for item in algebra["students"]} == {
        "Alex Rivera",
        "Sophia Patel",
    }
    assert reporting.get_class_progress("Biology")["total_students"] == 0


def test_teacher_report_contains_evidence_and_intervention_details(
    persistence_service,
):
    seed_database(persistence_service.factory)
    report = ProgressReportingService(
        persistence_service
    ).get_teacher_student_report("STU-204")
    assert report["student_id"] == "STU-204"
    assert report["current_status"] == "NEEDS_TEACHER"
    assert report["teacher_intervention_required"] is True
    assert report["intervention_reason"]
    assert report["escalations"][0]["target_mastery"] == 80
    assert report["escalations"][0]["current_mastery"] == 40


def test_attempt_cap_atomically_records_assessment_and_escalation(
    persistence_service,
):
    add_topic(persistence_service, attempts=MAX_LEARNING_ATTEMPTS - 1)
    for attempt, score in enumerate((40, 50, 60), start=1):
        add_assessment(
            persistence_service,
            "student-1",
            "Quadratic Equations",
            attempt,
            score,
            f"Strategy {attempt}",
        )

    class Context:
        user_id = "student-1"
        state = {
            "learning_plan": {
                "student_id": "student-1",
                "course_name": "Algebra II",
                "grade": "Grade 11",
                "current_topic": "Quadratic Equations",
                "learning_objective": "Demonstrate mastery of Quadratic Equations.",
                "diagnostic_score": 50,
                "identified_knowledge_gaps": ["factoring"],
                "concepts_understood": [],
                "target_mastery": 80,
                "recommended_strategy": "Worked examples",
                "planned_learning_steps": [
                    {
                        "title": "Review",
                        "description": "Practice",
                        "concept": "factoring",
                    }
                ],
                "next_planned_action": "Practice Quadratic Equations.",
            },
            "target_mastery": 80,
            MASTERY_ATTEMPT_STATE_KEY: MAX_LEARNING_ATTEMPTS - 1,
            COMPLETED_ASSESSMENT_IDS_STATE_KEY: [],
            QUIZ_QUESTIONS_STATE_KEY: [
                {
                    "question_id": "final-q",
                    "question": "Factor this expression.",
                    "expected_answer": "(x+1)(x+2)",
                }
            ],
            QUIZ_RESPONSES_STATE_KEY: {"final-q": "I need help."},
        }

    transition = MasteryService(persistence_service).evaluate(
        AssessmentResult(
            student_id="student-1",
            topic="Quadratic Equations",
            attempt_number=MAX_LEARNING_ATTEMPTS,
            total_questions=1,
            correct_answers=0,
            score_percentage=0,
            concept_results=[
                {
                    "concept": "factoring",
                    "correct": False,
                    "feedback": "Review factoring.",
                }
            ],
            identified_weaknesses=["factoring"],
            feedback="Please review factoring.",
            recommended_strategy="NEEDS_TEACHER",
            assessment_status="PENDING_MASTERY",
        ),
        Context(),
    )
    assert transition.status == MasteryStatus.NEEDS_TEACHER
    assert transition.terminal is True
    assert len(persistence_service.get_student_history("student-1")) == 4
    escalations = persistence_service.get_teacher_escalations(
        "student-1", "OPEN"
    )
    assert len(escalations) == 1
    assert escalations[0]["previous_scores"] == [40, 50, 60]
    assert escalations[0]["previous_strategies"][-1] == "STANDARD_EXPLANATION"
    assert escalations[0]["target_mastery"] == 80
    assert escalations[0]["current_mastery"] == 0
    assert persistence_service.get_learning_plan(
        "student-1", "Quadratic Equations"
    )["plan_status"] == "PAUSED"


def test_mastery_completion_completes_plan_without_creating_escalation(
    persistence_service,
):
    add_topic(persistence_service)
    persistence_service.complete_assessment(
        student_id="student-1",
        topic="Quadratic Equations",
        attempt_number=1,
        questions=[{"question_id": "q1", "question": "Solve."}],
        student_answers={"q1": "Correct"},
        correct_answers=1,
        score_percentage=100,
        identified_weaknesses=[],
        feedback="Correct.",
        teaching_strategy="WORKED_EXAMPLE",
        mastery_status="MASTERED",
        target_mastery=80,
        next_action="Continue to the approved next topic.",
    )
    assert persistence_service.get_teacher_escalations("student-1") == []
    assert persistence_service.get_learning_plan(
        "student-1", "Quadratic Equations"
    )["plan_status"] == "COMPLETED"


def test_teacher_escalation_transitions_append_notes_and_timestamp_resolution(
    persistence_service,
):
    seed_database(persistence_service.factory)
    escalation = persistence_service.get_teacher_escalations(
        "STU-204", "OPEN"
    )[0]
    started = persistence_service.update_teacher_escalation(
        escalation["escalation_id"],
        teacher_id="teacher-1",
        status="IN_PROGRESS",
        teacher_note="Scheduled a small-group review.",
    )
    assert started["escalation_status"] == "IN_PROGRESS"
    assert "teacher-1" in started["teacher_notes"]
    with pytest.raises(ValueError, match="Resolution notes are required"):
        persistence_service.update_teacher_escalation(
            escalation["escalation_id"],
            teacher_id="teacher-1",
            status="RESOLVED",
        )
    resolved = persistence_service.update_teacher_escalation(
        escalation["escalation_id"],
        teacher_id="teacher-1",
        status="RESOLVED",
        teacher_note="Reviewed the worked examples.",
        resolution_notes="Student will retry after guided practice.",
    )
    assert resolved["escalation_status"] == "RESOLVED"
    assert resolved["resolved_at"]
    assert "small-group review" in resolved["teacher_notes"]
    assert "guided practice" in resolved["resolution_notes"]
    assert persistence_service.get_teacher_escalations(
        "STU-204", "RESOLVED"
    )[0]["escalation_id"] == escalation["escalation_id"]
    with pytest.raises(ValueError, match="immutable"):
        persistence_service.update_teacher_escalation(
            escalation["escalation_id"],
            teacher_id="teacher-1",
            status="IN_PROGRESS",
        )


def test_teacher_updates_are_allowlisted_and_student_report_is_scoped(
    persistence_service, monkeypatch,
):
    tools.set_persistence_service(persistence_service)
    seed_database(persistence_service.factory)

    class Context:
        user_id = "student-user"

    with pytest.raises(PermissionError):
        get_teacher_student_report("STU-204", Context())
    with pytest.raises(PermissionError):
        update_teacher_escalation("escalation-id", Context(), "IN_PROGRESS")

    monkeypatch.setenv("TEACHER_USER_IDS", "teacher-user")

    class TeacherContext:
        user_id = "teacher-user"

    assert get_teacher_student_report("STU-204", TeacherContext())[
        "teacher_intervention_required"
    ]
    student_report = ProgressReportingService(
        persistence_service
    ).get_student_report("STU-204")
    assert "escalations" not in student_report
    assert "teacher_notes" not in str(student_report)


def test_mcp_reporting_tools_use_authorization_and_persist_updates(
    persistence_service, monkeypatch,
):
    tools.set_persistence_service(persistence_service)
    seed_database(persistence_service.factory)
    denied = tools.get_teacher_student_report("STU-204", "student-user")
    assert denied["error"]["code"] == "FORBIDDEN"

    monkeypatch.setenv("TEACHER_USER_IDS", "teacher-user")
    report = tools.get_teacher_student_report("teacher-user", "STU-204")
    assert report["ok"] and report["data"]["student_name"] == "Sophia Patel"
    topic_report = tools.get_topic_wise_progress("STU-204")
    assert topic_report["ok"]
    assert topic_report["data"]["topics"][0]["topic"] == "Complex Numbers"
    class_report = tools.get_class_progress("teacher-user", "Algebra II")
    assert class_report["ok"] and class_report["data"]["total_students"] == 2
    history = tools.get_assessment_trends("STU-204")
    assert history["ok"] and history["data"]["assessments"] == []

    escalation = persistence_service.get_teacher_escalations("STU-204", "OPEN")[0]
    updated = tools.update_teacher_escalation(
        "teacher-user",
        escalation["escalation_id"],
        "IN_PROGRESS",
        teacher_note="Teacher reviewed the report.",
    )
    assert updated["ok"]
    persisted = persistence_service.get_teacher_escalation(
        escalation["escalation_id"]
    )
    assert persisted["escalation_status"] == "IN_PROGRESS"
    assert "Teacher reviewed" in persisted["teacher_notes"]
    tools.set_persistence_service(None)


def test_initialize_database_migrates_existing_escalation_schema(tmp_path):
    engine = make_engine(f"sqlite:///{(tmp_path / 'legacy.db').as_posix()}")
    from database.models import Student

    Student.__table__.create(engine)
    with engine.begin() as connection:
        connection.execute(
            text(
                "CREATE TABLE teacher_escalations ("
                "escalation_id VARCHAR(36) PRIMARY KEY, "
                "student_id VARCHAR(128) NOT NULL, topic VARCHAR(200) NOT NULL, "
                "reason TEXT NOT NULL, total_attempts INTEGER NOT NULL, "
                "previous_strategies JSON NOT NULL, latest_score FLOAT NOT NULL, "
                "escalation_status VARCHAR(20) NOT NULL, created_at DATETIME NOT NULL, "
                "resolved_at DATETIME, "
                "FOREIGN KEY(student_id) REFERENCES students(student_id))"
            )
        )
        connection.execute(
            text(
                "CREATE UNIQUE INDEX uq_escalation_open_student_topic "
                "ON teacher_escalations(student_id, topic) "
                "WHERE escalation_status = 'OPEN'"
            )
        )
    initialize_database(engine)
    columns = {
        column["name"]
        for column in inspect(engine).get_columns("teacher_escalations")
    }
    indexes = {
        index["name"] for index in inspect(engine).get_indexes("teacher_escalations")
    }
    assert {
        "previous_scores",
        "target_mastery",
        "current_mastery",
        "teacher_notes",
        "resolution_notes",
    } <= columns
    assert "uq_escalation_unresolved_student_topic" in indexes
    assert "uq_escalation_open_student_topic" not in indexes
    engine.dispose()
