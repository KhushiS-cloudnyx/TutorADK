"""LLM-backed personalized curriculum plan generation."""

import json
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from models.curriculum import CurriculumPlan, LearningStep
from models.diagnostic import DiagnosticResult
from models.student_profile import StudentProfile
from services.structured_llm import (
    ModelResponseError,
    request_json,
)

PLANNING_SYSTEM_PROMPT = """
You are an evidence-based curriculum planner. Use the student's profile and
diagnostic results to build a realistic personalized learning path. Prioritize
knowledge gaps, build on demonstrated strengths, and align each step with the
learning objective and target mastery. Return only a JSON object with all
recommendation fields: "recommended_strategy", "planned_learning_steps" as
objects with "title", "description", and "concept", and one concrete
"next_planned_action". Do not return or modify student identity, course, grade,
topic, learning objective, diagnostic score, knowledge gaps, understood
concepts, or target mastery; those fields are supplied by the application.
""".strip()


class StructuredLearningAction(BaseModel):
    """Structured form some models use for a single next action."""

    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=150)
    description: str = Field(min_length=1, max_length=350)


class PlanningRecommendations(BaseModel):
    """Model-generated portion of a validated curriculum plan."""

    model_config = ConfigDict(extra="forbid")

    recommended_strategy: str = Field(min_length=1, max_length=1500)
    planned_learning_steps: list[LearningStep] = Field(min_length=1, max_length=12)
    next_planned_action: (
        Annotated[str, Field(min_length=1, max_length=500)]
        | StructuredLearningAction
    )


class CurriculumPlannerService:
    """Generate and validate an Ollama-backed learning plan."""

    async def generate_plan(
        self,
        profile: StudentProfile,
        diagnostic: DiagnosticResult,
    ) -> CurriculumPlan:
        payload = await request_json(
            PLANNING_SYSTEM_PROMPT,
            json.dumps(
                {
                    "student_profile": profile.model_dump(mode="json"),
                    "diagnostic_result": diagnostic.model_dump(mode="json"),
                },
                ensure_ascii=True,
            ),
        )
        try:
            recommendations_data = payload.get("curriculum_plan", payload)
            recommendations = PlanningRecommendations.model_validate(
                recommendations_data
            )
        except ValidationError as error:
            raise ModelResponseError(
                "The Ollama model returned invalid curriculum recommendations."
            ) from error

        next_action = recommendations.next_planned_action
        if isinstance(next_action, StructuredLearningAction):
            next_action = f"{next_action.title}: {next_action.description}"

        return CurriculumPlan(
            student_id=profile.student_id,
            course_name=profile.course_name,
            grade=profile.grade,
            current_topic=profile.current_topic,
            learning_objective=profile.learning_objective,
            diagnostic_score=diagnostic.score_percentage,
            identified_knowledge_gaps=diagnostic.identified_knowledge_gaps,
            concepts_understood=diagnostic.concepts_understood,
            target_mastery=profile.target_mastery,
            recommended_strategy=recommendations.recommended_strategy,
            planned_learning_steps=recommendations.planned_learning_steps,
            next_planned_action=next_action,
        )
