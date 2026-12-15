"""Adaptive tutor explanation generation."""

import json

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from config.learning_config import TeachingStrategy
from models.curriculum import CurriculumPlan
from services.structured_llm import (
    ModelResponseError,
    request_json,
)


class TutorExplanation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    explanation: str = Field(min_length=20, max_length=4000)
    key_concepts: list[str] = Field(min_length=1, max_length=12)
    check_for_understanding: str = Field(min_length=5, max_length=500)


TUTOR_SYSTEM_PROMPT = """
You are a supportive tutor. Teach only the student's current objective and
identified weaknesses. Follow the supplied teaching strategy exactly. Use
grade-appropriate language, explanations, examples, hints, and a focused
check for understanding. Return only a JSON object with "explanation",
"key_concepts", and "check_for_understanding".
""".strip()


def strategy_instructions(strategy: TeachingStrategy) -> str:
    return {
        TeachingStrategy.STANDARD_EXPLANATION:
            "Give a clear conceptual explanation, define key terms, and use a "
            "step-by-step breakdown.",
        TeachingStrategy.WORKED_EXAMPLE:
            "Teach through a solved example, showing every intermediate step "
            "and explaining why it is necessary.",
        TeachingStrategy.VISUAL_EXPLANATION:
            "Use a structured textual flow or ASCII diagram and explain the "
            "relationships between concepts.",
        TeachingStrategy.SIMPLER_ANALOGY:
            "Explain with a familiar real-world comparison in simpler language.",
        TeachingStrategy.NEEDS_TEACHER:
            "Explain that the student needs a teacher review; do not invent "
            "another learning attempt.",
    }[strategy]


class TutorService:
    async def explain(
        self,
        plan: CurriculumPlan,
        strategy: TeachingStrategy,
        weak_concepts: list[str],
        feedback: str | None = None,
        current_mastery: float = 0,
        remaining_attempts: int = 0,
    ) -> TutorExplanation:
        payload = await request_json(
            TUTOR_SYSTEM_PROMPT,
            json.dumps(
                {
                    "course_name": plan.course_name,
                    "grade": plan.grade,
                    "topic": plan.current_topic,
                    "learning_objective": plan.learning_objective,
                    "weak_concepts": weak_concepts,
                    "teaching_strategy": strategy.value,
                    "strategy_instruction": strategy_instructions(strategy),
                    "previous_assessment_feedback": feedback,
                    "current_mastery": current_mastery,
                    "remaining_attempts": remaining_attempts,
                },
                ensure_ascii=True,
            ),
        )
        try:
            return TutorExplanation.model_validate(payload)
        except ValidationError as error:
            raise ModelResponseError(
                "The Ollama model returned an invalid tutor explanation."
            ) from error
