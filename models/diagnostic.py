"""Validated diagnostic question, response, and result models."""

from pydantic import BaseModel, ConfigDict, Field


class DiagnosticQuestion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=5, max_length=1000)
    concept: str = Field(min_length=1, max_length=200)
    expected_answer: str = Field(min_length=1, max_length=1500)
    rubric: str = Field(min_length=1, max_length=1000)


class DiagnosticQuestionSet(BaseModel):
    model_config = ConfigDict(extra="forbid")

    questions: list[DiagnosticQuestion] = Field(min_length=1, max_length=10)


class AnswerEvaluation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    awarded_points: float = Field(ge=0, le=1)
    feedback: str = Field(min_length=1, max_length=1000)


class DiagnosticAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str
    concept: str
    answer: str
    awarded_points: float = Field(ge=0, le=1)
    feedback: str


class DiagnosticResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    score_percentage: float = Field(ge=0, le=100)
    questions_answered: int = Field(ge=1)
    identified_knowledge_gaps: list[str]
    concepts_understood: list[str]
    answers: list[DiagnosticAnswer]

    @classmethod
    def from_answers(cls, answers: list[DiagnosticAnswer]) -> "DiagnosticResult":
        if not answers:
            raise ValueError("A diagnostic result requires at least one answer.")
        score = sum(answer.awarded_points for answer in answers) / len(answers) * 100
        gaps = list(
            dict.fromkeys(
                answer.concept for answer in answers if answer.awarded_points < 1
            )
        )
        understood = list(
            dict.fromkeys(
                answer.concept for answer in answers if answer.awarded_points >= 1
            )
        )
        return cls(
            score_percentage=round(score, 1),
            questions_answered=len(answers),
            identified_knowledge_gaps=gaps,
            concepts_understood=understood,
            answers=answers,
        )
