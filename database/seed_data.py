"""Idempotently seed synthetic demonstration students and progress."""

from sqlalchemy.orm import Session, sessionmaker

from database.database import (
    SessionLocal,
    initialize_database,
    session_scope,
)
from database.repositories import (
    EscalationRepository,
    LearningPlanRepository,
    ProgressRepository,
    StudentRepository,
)

SEED_STUDENTS = [
    {
        "student_id": "STU-201",
        "name": "Alex Rivera",
        "course": "Algebra II",
        "grade": "Grade 11",
        "topic": "Quadratic Equations",
        "target": 85,
        "mastery": 92,
        "diagnostic": 60,
        "attempts": 2,
        "pacing": "ON_SCHEDULE",
        "status": "MASTERED",
        "strategy": "Socratic questioning",
        "next_action": "Advance to Polynomial Functions.",
    },
    {
        "student_id": "STU-202",
        "name": "Maya Lin",
        "course": "AP Python Programming",
        "grade": "Grade 12",
        "topic": "Recursion & Trees",
        "target": 80,
        "mastery": 52,
        "diagnostic": 45,
        "attempts": 3,
        "pacing": "BEHIND_SCHEDULE",
        "status": "IN_REMEDIATION",
        "strategy": "Worked examples and visual explanations",
        "next_action": "Reteach the call-stack concept.",
    },
    {
        "student_id": "STU-203",
        "name": "Liam Chen",
        "course": "Physics Mechanics",
        "grade": "Grade 11",
        "topic": "Newton's Second Law",
        "target": 85,
        "mastery": 88,
        "diagnostic": 75,
        "attempts": 1,
        "pacing": "ON_SCHEDULE",
        "status": "MASTERED",
        "strategy": "Conceptual proofs",
        "next_action": "Advance to Circular Motion.",
    },
    {
        "student_id": "STU-204",
        "name": "Sophia Patel",
        "course": "Algebra II",
        "grade": "Grade 11",
        "topic": "Complex Numbers",
        "target": 80,
        "mastery": 40,
        "diagnostic": 30,
        "attempts": 4,
        "pacing": "STUCK",
        "status": "NEEDS_TEACHER",
        "strategy": "Simpler analogy",
        "next_action": "Teacher intervention.",
    },
]


def seed_database(factory: sessionmaker[Session] = SessionLocal) -> int:
    initialize_database(factory.kw.get("bind"))
    seeded = 0
    with session_scope(factory) as session:
        students = StudentRepository(session)
        progress = ProgressRepository(session)
        plans = LearningPlanRepository(session)
        escalations = EscalationRepository(session)
        for item in SEED_STUDENTS:
            students.create(
                item["student_id"], item["name"], item["course"], item["grade"]
            )
            progress.save(
                item["student_id"],
                item["topic"],
                target_mastery=item["target"],
                current_mastery=item["mastery"],
                diagnostic_score=item["diagnostic"],
                attempts=item["attempts"],
                pacing_status=item["pacing"],
                mastery_status=item["status"],
                current_teaching_strategy=item["strategy"],
                next_action=item["next_action"],
            )
            if plans.get(item["student_id"], item["topic"]) is None:
                plans.save(
                    student_id=item["student_id"],
                    topic=item["topic"],
                    learning_objectives=[
                        f"Demonstrate mastery of {item['topic']}."
                    ],
                    knowledge_gaps=[],
                    learning_steps=[
                        {
                            "title": f"Review {item['topic']}",
                            "description": item["next_action"],
                            "concept": item["topic"],
                        }
                    ],
                    target_mastery=item["target"],
                    plan_status=(
                        "COMPLETED"
                        if item["status"] == "MASTERED"
                        else "ACTIVE"
                    ),
                )
            if item["status"] == "NEEDS_TEACHER":
                escalations.create_or_reuse(
                    student_id=item["student_id"],
                    topic=item["topic"],
                    reason="Seed demonstration: mastery target was not reached.",
                    total_attempts=item["attempts"],
                    previous_strategies=[item["strategy"]],
                    latest_score=item["mastery"],
                    target_mastery=item["target"],
                    current_mastery=item["mastery"],
                )
            seeded += 1
    return seeded


if __name__ == "__main__":
    print(f"Seeded {seed_database()} synthetic students.")
