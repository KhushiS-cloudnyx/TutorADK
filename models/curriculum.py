"""Validated personalized curriculum plan data."""

from pydantic import BaseModel, ConfigDict, Field


class LearningStep(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=160)
    description: str = Field(min_length=1, max_length=1000)
    concept: str = Field(min_length=1, max_length=200)


class CurriculumPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")

    student_id: str = Field(min_length=1)
    course_name: str = Field(min_length=1)
    grade: str = Field(min_length=1)
    current_topic: str = Field(min_length=1)
    learning_objective: str = Field(min_length=1)
    diagnostic_score: float = Field(ge=0, le=100)
    identified_knowledge_gaps: list[str]
    concepts_understood: list[str]
    target_mastery: int = Field(ge=1, le=100)
    recommended_strategy: str = Field(min_length=1, max_length=1500)
    planned_learning_steps: list[LearningStep] = Field(min_length=1, max_length=12)
    next_planned_action: str = Field(min_length=1, max_length=500)
