from sqlalchemy.orm import sessionmaker

from database.seed_data import seed_database
from models.curriculum import CurriculumPlan
from models.student_profile import StudentProfile
from models.quiz import AssessmentResult
from services.learning_state import (
    COMPLETED_ASSESSMENT_IDS_STATE_KEY,
    MASTERY_ATTEMPT_STATE_KEY,
    QUIZ_QUESTIONS_STATE_KEY,
    QUIZ_RESPONSES_STATE_KEY,
)
from services.mastery_service import MasteryService


def test_seed_data_is_idempotent(db_engine):
    factory = sessionmaker(bind=db_engine, expire_on_commit=False)
    assert seed_database(factory) == 4
    assert seed_database(factory) == 4
    from services.persistence_service import PersistenceService

    service = PersistenceService(factory)
    assert len(service.list_students()) == 4
    assert len(service.get_teacher_escalations("STU-204", "OPEN")) == 1


def test_plan_assessment_and_progress_survive_service_recreation(
    persistence_service, db_factory
):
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
                "title": "Review",
                "description": "Review chlorophyll's role.",
                "concept": "chlorophyll",
            }
        ],
        next_planned_action="Explain chlorophyll.",
    )
    persistence_service.save_learning_plan(plan, 45)
    persistence_service.complete_assessment(
        student_id=profile.student_id,
        topic=profile.current_topic,
        attempt_number=1,
        questions=[
            {
                "question_id": "q1",
                "question": "What does chlorophyll do?",
                "expected_answer": "Absorbs light.",
            }
        ],
        student_answers={"q1": "It absorbs light"},
        correct_answers=1,
        score_percentage=100,
        identified_weaknesses=[],
        feedback="Correct.",
        teaching_strategy="WORKED_EXAMPLE",
        mastery_status="MASTERED",
        target_mastery=80,
        next_action="Continue to the next topic.",
    )
    restored_service = type(persistence_service)(db_factory)
    restored = restored_service.restore_student_context("student-1")
    assert restored["student"]["name"] == "Maya"
    assert restored["learning_plan"]["topic"] == "Photosynthesis"
    assert restored["latest_assessment"]["score_percentage"] == 100
    assert "expected_answer" not in restored["latest_assessment"]["questions"][0]
    assert restored_service.get_student_progress("student-1")["mastery_status"] == "MASTERED"


def test_mastery_service_atomically_persists_assessment_and_progress(
    persistence_service,
):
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
                "description": "Review light absorption.",
                "concept": "chlorophyll",
            }
        ],
        next_planned_action="Explain chlorophyll.",
    )
    persistence_service.save_learning_plan(plan, 45)

    class Context:
        user_id = "student-1"
        state = {
            "learning_plan": plan.model_dump(mode="json"),
            "target_mastery": 80,
            MASTERY_ATTEMPT_STATE_KEY: 0,
            COMPLETED_ASSESSMENT_IDS_STATE_KEY: [],
            QUIZ_QUESTIONS_STATE_KEY: [
                {
                    "question_id": "q1",
                    "question": "What does chlorophyll absorb?",
                    "expected_answer": "Light.",
                }
            ],
            QUIZ_RESPONSES_STATE_KEY: {"q1": "Light"},
        }

    result = AssessmentResult(
        student_id="student-1",
        topic="Photosynthesis",
        attempt_number=1,
        total_questions=1,
        correct_answers=1,
        score_percentage=100,
        concept_results=[
            {
                "concept": "chlorophyll",
                "correct": True,
                "feedback": "Correct.",
            }
        ],
        identified_weaknesses=[],
        feedback="Correct.",
        recommended_strategy="STANDARD_EXPLANATION",
        assessment_status="PENDING_MASTERY",
    )
    transition = MasteryService(persistence_service).evaluate(result, Context())
    assert transition.status == "MASTERED"
    assert len(persistence_service.get_student_history("student-1")) == 1
    progress = persistence_service.get_student_progress("student-1")
    assert progress["current_mastery"] == 100
    assert progress["attempts"] == 1


def test_new_adk_session_restores_persisted_learning_state(
    persistence_service, db_factory, monkeypatch
):
    import services.persistence_service as persistence_module

    monkeypatch.setattr(persistence_module, "SessionLocal", db_factory)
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
                "description": "Review light absorption.",
                "concept": "chlorophyll",
            }
        ],
        next_planned_action="Explain chlorophyll.",
    )
    persistence_service.save_learning_plan(plan, 45)
    persistence_service.save_progress(
        "student-1",
        "Photosynthesis",
        target_mastery=80,
        current_mastery=50,
        diagnostic_score=45,
        attempts=2,
        mastery_status="IN_REMEDIATION",
        current_teaching_strategy="VISUAL_EXPLANATION",
        next_action="Review the chlorophyll diagram.",
    )

    class Context:
        user_id = "student-1"
        state = {}

    from services.student_workflow import (
        restore_student_learning_state,
    )

    restored = restore_student_learning_state(Context())
    assert restored["restored"]
    assert restored["attempts"] == 2
    assert restored["mastery_status"] == "IN_REMEDIATION"
    assert restored["next_action"] == "Review the chlorophyll diagram."
