"""Opt-in live ADK-to-Ollama integration test."""

import asyncio
import os

import pytest
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types

from agent import root_agent
from config.model_config import OllamaSettings
from models.curriculum import CurriculumPlan
from models.diagnostic import (
    DiagnosticAnswer,
    DiagnosticQuestion,
    DiagnosticResult,
)
from models.student_profile import StudentProfile
from services.curriculum_planning import (
    CurriculumPlannerService,
)
from services.diagnostic_assessment import (
    DiagnosticAssessmentService,
    build_diagnostic_result,
)
from services.ollama_service import verify_ollama_model
from config.learning_config import TeachingStrategy
from services.quiz_service import QuizService
from services.tutor_service import TutorService

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_OLLAMA_INTEGRATION_TESTS") != "1",
    reason="Set RUN_OLLAMA_INTEGRATION_TESTS=1 to call the real Ollama model.",
)


def test_actual_ollama_invocation():
    async def invoke():
        settings = OllamaSettings.from_environment()
        verify_ollama_model(settings)
        user_id = "ollama_integration_student"
        app_name = root_agent.name
        session_service = InMemorySessionService()
        session = await session_service.create_session(
            app_name=app_name,
            user_id=user_id,
        )
        runner = Runner(
            agent=root_agent,
            app_name=app_name,
            session_service=session_service,
        )
        events = [
            event
            async for event in runner.run_async(
                user_id=user_id,
                session_id=session.id,
                new_message=types.Content(
                    role="user",
                    parts=[
                        types.Part(
                            text="Greet me and ask which course and topic I want to learn."
                        )
                    ],
                ),
            )
        ]
        response = "\n".join(
            part.text
            for event in events
            if event.author == app_name and event.content and event.content.parts
            for part in event.content.parts
            if part.text
        )
        assert response.strip()
        assert not response.lstrip().startswith("{")
        assert "course" in response.lower()
        assert "topic" in response.lower()
        print(f"Live Ollama response: {response}")
        return response

    assert asyncio.run(invoke()).strip()


def test_actual_ollama_diagnostic_assessment_and_plan():
    async def generate_question():
        settings = OllamaSettings.from_environment()
        verify_ollama_model(settings)
        profile = StudentProfile(
            student_id="ollama_learning_workflow",
            student_name="Alex",
            course_name="Biology",
            grade="Grade 10",
            current_topic="Photosynthesis",
            learning_objective=(
                "Explain how light energy is converted into chemical energy."
            ),
            target_mastery=80,
        )
        questions = await DiagnosticAssessmentService().generate_questions(
            profile,
            question_count=1,
        )
        assert len(questions) == 1
        assert isinstance(questions[0], DiagnosticQuestion)
        assert questions[0].question.strip()
        print(f"Actual Ollama diagnostic question: {questions[0].model_dump_json()}")

        answer = await DiagnosticAssessmentService().assess_answer(
            profile,
            questions[0],
            "Chlorophyll absorbs light energy.",
        )
        diagnostic = build_diagnostic_result([answer])
        assert isinstance(diagnostic, DiagnosticResult)
        print(f"Actual Ollama diagnostic result: {diagnostic.model_dump_json()}")

        plan = await CurriculumPlannerService().generate_plan(profile, diagnostic)
        assert isinstance(plan, CurriculumPlan)
        print(f"Actual Ollama curriculum plan: {plan.model_dump_json(indent=2)}")

    asyncio.run(generate_question())


def test_actual_ollama_curriculum_plan_generation():
    async def generate_plan():
        settings = OllamaSettings.from_environment()
        verify_ollama_model(settings)
        profile = StudentProfile(
            student_id="ollama_planning_workflow",
            student_name="Alex",
            course_name="Biology",
            grade="Grade 10",
            current_topic="Photosynthesis",
            learning_objective=(
                "Explain how light energy is converted into chemical energy."
            ),
            target_mastery=80,
        )
        diagnostic = DiagnosticResult(
            score_percentage=80,
            questions_answered=1,
            identified_knowledge_gaps=[
                "Role of chlorophyll in photosynthesis"
            ],
            concepts_understood=[],
            answers=[
                DiagnosticAnswer(
                    question=(
                        "What is the primary role of chlorophyll in "
                        "photosynthesis?"
                    ),
                    concept="Role of chlorophyll in photosynthesis",
                    answer="Chlorophyll absorbs light energy.",
                    awarded_points=0.8,
                    feedback=(
                        "The student identified light absorption but omitted "
                        "energy transfer to other pigments."
                    ),
                )
            ],
        )

        plan = await CurriculumPlannerService().generate_plan(profile, diagnostic)
        assert isinstance(plan, CurriculumPlan)
        assert plan.student_id == profile.student_id
        assert plan.identified_knowledge_gaps == diagnostic.identified_knowledge_gaps
        print(f"Actual Ollama curriculum plan: {plan.model_dump_json(indent=2)}")

    asyncio.run(generate_plan())


def test_actual_ollama_tutor_and_quiz_smoke():
    async def smoke():
        settings = OllamaSettings.from_environment()
        verify_ollama_model(settings)
        plan = CurriculumPlan(
            student_id="ollama_mvp3_smoke",
            course_name="Biology",
            grade="Grade 10",
            current_topic="Photosynthesis",
            learning_objective=(
                "Explain how light energy is converted into chemical energy."
            ),
            diagnostic_score=60,
            identified_knowledge_gaps=[
                "Role of chlorophyll in photosynthesis"
            ],
            concepts_understood=[],
            target_mastery=80,
            recommended_strategy="Use a diagram and worked example.",
            planned_learning_steps=[
                {
                    "title": "Review chlorophyll",
                    "description": "Explain how chlorophyll transfers absorbed energy.",
                    "concept": "Role of chlorophyll",
                }
            ],
            next_planned_action="Explain the role of chlorophyll.",
        )
        explanation = await TutorService().explain(
            plan,
            TeachingStrategy.WORKED_EXAMPLE,
            ["Role of chlorophyll in photosynthesis"],
            "Review energy transfer to pigments.",
            60,
            3,
        )
        assert explanation.explanation.strip()
        print(
            f"Actual Ollama tutor explanation: "
            f"{explanation.model_dump_json(indent=2)}"
        )

        questions = await QuizService().generate_questions(
            plan,
            weak_concepts=["Role of chlorophyll in photosynthesis"],
            question_count=1,
        )
        assert len(questions) == 1
        print(f"Actual Ollama quiz question: {questions[0].model_dump_json()}")

    asyncio.run(smoke())
