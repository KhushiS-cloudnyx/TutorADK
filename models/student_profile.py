"""Validated student profile data."""

from pydantic import BaseModel, ConfigDict, Field, field_validator

from config.learning_config import DEFAULT_TARGET_MASTERY


class StudentProfile(BaseModel):
    """Student context used to personalize diagnostic and learning plans."""

    model_config = ConfigDict(extra="forbid")

    student_id: str = Field(min_length=1, max_length=128)
    student_name: str = Field(min_length=1, max_length=120)
    course_name: str = Field(min_length=1, max_length=160)
    grade: str = Field(min_length=1, max_length=80)
    current_topic: str = Field(min_length=1, max_length=200)
    learning_objective: str = Field(min_length=1, max_length=500)
    target_mastery: int = Field(default=DEFAULT_TARGET_MASTERY, ge=1, le=100)

    @field_validator(
        "student_id",
        "student_name",
        "course_name",
        "grade",
        "current_topic",
        "learning_objective",
    )
    @classmethod
    def strip_and_reject_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("This field must not be blank.")
        return value
