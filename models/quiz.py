"""Pydantic schemas for quizzes and assessment results."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class QuizQuestion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question_id: str = Field(min_length=1, max_length=100)
    question: str = Field(min_length=5, max_length=1000)
    question_type: Literal["multiple_choice", "short_answer"]
    options: list[str] = Field(default_factory=list, max_length=8)
    expected_answer: str = Field(min_length=1, max_length=1500)
    concept_tested: str = Field(min_length=1, max_length=200)
    difficulty: Literal["easy", "medium", "hard"] = "medium"

    @field_validator("question_id", mode="before")
    @classmethod
    def normalize_question_id(cls, value: object) -> str:
        return str(value).strip()

    @field_validator("question_type", mode="before")
    @classmethod
    def normalize_question_type(cls, value: object) -> str:
        normalized = str(value).strip().lower().replace("-", "_").replace(" ", "_")
        if "multiple" in normalized or normalized in {"mc", "mcq"}:
            return "multiple_choice"
        if "short" in normalized:
            return "short_answer"
        return normalized

    @field_validator("options", mode="before")
    @classmethod
    def normalize_options(cls, value: object) -> list[str]:
        if value is None:
            return []
        if isinstance(value, list):
            return [str(item).strip() for item in value if str(item).strip()]
        return []

    def student_view(self) -> dict[str, object]:
        return {
            "question_id": self.question_id,
            "question": self.question,
            "question_type": self.question_type,
            "options": self.options if self.question_type == "multiple_choice" else [],
            "concept_tested": self.concept_tested,
            "difficulty": self.difficulty,
        }


class ConceptResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    concept: str = Field(min_length=1, max_length=200)
    correct: bool
    feedback: str = Field(min_length=1, max_length=1000)


class AssessmentResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    student_id: str = Field(min_length=1)
    topic: str = Field(min_length=1)
    attempt_number: int = Field(ge=1)
    total_questions: int = Field(ge=1)
    correct_answers: int = Field(ge=0)
    score_percentage: float = Field(ge=0, le=100)
    concept_results: list[ConceptResult]
    identified_weaknesses: list[str]
    feedback: str = Field(min_length=1, max_length=2000)
    recommended_strategy: str = Field(min_length=1)
    assessment_status: str = Field(min_length=1)
