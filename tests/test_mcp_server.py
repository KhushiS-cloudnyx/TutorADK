import pytest
from sqlalchemy.exc import SQLAlchemyError

from learning_mcp_server import tools
from models.curriculum import CurriculumPlan
from models.student_profile import StudentProfile


@pytest.fixture(autouse=True)
def inject_test_persistence(persistence_service):
    tools.set_persistence_service(persistence_service)
    yield
    tools.set_persistence_service(None)


def create_student_and_plan(persistence_service):
    profile = StudentProfile(
        student_id="student-1",
        student_name="Maya",
        course_name="Biology",
        grade="Grade 10",
        current_topic="Photosynthesis",
        learning_objective="Explain photosynthesis.",
        target_mastery=80,
    )
    persistence_service.save_student_profile(profile)
    plan = CurriculumPlan(
        student_id=profile.student_id,
        course_name=profile.course_name,
        grade=profile.grade,
        current_topic=profile.current_topic,
        learning_objective=profile.learning_objective,
        diagnostic_score=45,
        identified_knowledge_gaps=["chlorophyll"],
        concepts_understood=[],
        target_mastery=80,
        recommended_strategy="Worked examples",
        planned_learning_steps=[
            {
                "title": "Review chlorophyll",
                "description": "Review how chlorophyll absorbs light.",
                "concept": "chlorophyll",
            }
        ],
        next_planned_action="Explain chlorophyll.",
    )
    persistence_service.save_learning_plan(plan, 45)


def test_all_fourteen_mcp_tools_are_registered():
    assert [tool.__name__ for tool in tools.MCP_TOOL_FUNCTIONS] == [
        "get_student_profile",
        "get_student_progress",
        "update_student_mastery",
        "save_assessment_result",
        "get_learning_plan",
        "update_learning_plan",
        "get_student_history",
        "create_teacher_escalation",
        "get_teacher_escalations",
        "get_topic_wise_progress",
        "get_class_progress",
        "update_teacher_escalation",
        "get_assessment_trends",
        "get_teacher_student_report",
    ]


def test_profile_progress_and_learning_plan_tools(persistence_service):
    create_student_and_plan(persistence_service)
    profile = tools.get_student_profile("student-1")
    progress = tools.get_student_progress("student-1", "Photosynthesis")
    plan = tools.get_learning_plan("student-1", "Photosynthesis")
    assert profile["ok"] and profile["data"]["name"] == "Maya"
    assert progress["ok"] and progress["data"]["target_mastery"] == 80
    assert plan["ok"] and plan["data"]["knowledge_gaps"] == ["chlorophyll"]

    updated = tools.update_learning_plan(
        "student-1",
        "Photosynthesis",
        knowledge_gaps=["energy transfer"],
    )
    assert updated["ok"]
    assert updated["data"]["knowledge_gaps"] == ["energy transfer"]


def test_mastery_assessment_history_and_escalation_tools(
    persistence_service, monkeypatch
):
    monkeypatch.setenv("TEACHER_USER_IDS", "teacher-1")
    create_student_and_plan(persistence_service)
    updated = tools.update_student_mastery(
        "student-1", "Photosynthesis", 85, "MASTERED"
    )
    assert updated["ok"] and updated["data"]["persisted"]

    saved = tools.save_assessment_result(
        student_id="student-1",
        topic="Photosynthesis",
        attempt_number=1,
        questions=[
            {
                "question_id": "q1",
                "question": "What does chlorophyll do?",
                "expected_answer": "Absorbs light.",
            }
        ],
        student_answers={"q1": "Absorbs light"},
        score_percentage=100,
        correct_answers=1,
        feedback="Correct.",
        identified_weaknesses=[],
        teaching_strategy="WORKED_EXAMPLE",
        assessment_status="MASTERED",
    )
    assert saved["ok"] and saved["data"]["assessment_id"]
    assert "expected_answer" not in str(saved)

    history = tools.get_student_history("student-1", "Photosynthesis")
    assert history["ok"]
    assert len(history["data"]["assessments"]) == 1
    assert "expected_answer" not in str(history["data"])

    escalation = tools.create_teacher_escalation(
        "teacher-1",
        "student-1",
        "Photosynthesis",
        "Target not met.",
        4,
        ["WORKED_EXAMPLE", "VISUAL_EXPLANATION"],
        40,
    )
    reused = tools.create_teacher_escalation(
        "teacher-1",
        "student-1",
        "Photosynthesis",
        "Different reason is not used for a duplicate.",
        4,
        ["SIMPLER_ANALOGY"],
        40,
    )
    assert escalation["ok"] and not escalation["data"]["reused_existing"]
    assert reused["ok"] and reused["data"]["reused_existing"]
    listed = tools.get_teacher_escalations("teacher-1", "student-1", "OPEN")
    assert len(listed["data"]["escalations"]) == 1


def test_teacher_mcp_tools_require_an_allowlisted_teacher(persistence_service):
    create_student_and_plan(persistence_service)
    class_report = tools.get_class_progress("student-1", "Biology")
    escalation_list = tools.get_teacher_escalations("student-1")
    assert class_report["error"]["code"] == "FORBIDDEN"
    assert escalation_list["error"]["code"] == "FORBIDDEN"


def test_mcp_tools_validate_missing_students_and_values():
    missing = tools.get_student_profile("nobody")
    invalid = tools.update_student_mastery(
        "nobody", "Topic", 101, "NOT_A_STATUS"
    )
    assert not missing["ok"]
    assert missing["error"]["code"] == "INVALID_OPERATION"
    assert not invalid["ok"]
    assert invalid["error"]["code"] == "VALIDATION_ERROR"


def test_mcp_tools_return_safe_database_errors(monkeypatch):
    class BrokenService:
        def get_student_profile(self, _student_id):
            raise SQLAlchemyError("secret connection string")

    tools.set_persistence_service(BrokenService())
    response = tools.get_student_profile("student-1")
    assert response["error"]["code"] == "DATABASE_ERROR"
    assert "secret connection string" not in str(response)
