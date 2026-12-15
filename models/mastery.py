"""Structured mastery transition and loop state."""

from pydantic import BaseModel, ConfigDict, Field

from config.learning_config import (
    MasteryStatus,
    TeachingStrategy,
)


class MasteryTransition(BaseModel):
    model_config = ConfigDict(extra="forbid")

    student_id: str = Field(min_length=1)
    topic: str = Field(min_length=1)
    assessment_id: str = Field(min_length=1)
    attempt_number: int = Field(ge=1)
    score_percentage: float = Field(ge=0, le=100)
    target_mastery: int = Field(ge=1, le=100)
    current_mastery: float = Field(ge=0, le=100)
    status: MasteryStatus
    selected_strategy: TeachingStrategy
    next_planned_action: str = Field(min_length=1)
    terminal: bool
