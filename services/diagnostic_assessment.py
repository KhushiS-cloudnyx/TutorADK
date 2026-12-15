"""LLM-generated diagnostic questions and answer evaluations."""

import json

from pydantic import ValidationError

from models.diagnostic import (
    AnswerEvaluation,
    DiagnosticAnswer,
    DiagnosticQuestion,
    DiagnosticQuestionSet,
    DiagnosticResult,
)
from models.student_profile import StudentProfile
from services.structured_llm import (
    ModelResponseError,
    request_json,
)

QUESTION_SYSTEM_PROMPT = """
Create fair, concise diagnostic questions for a student. Return only a JSON
object with a "questions" array. Each question must have exactly these fields:
"question", "concept", "expected_answer", and "rubric". Questions must assess
the requested topic at the student's grade level. Vary question formats and
avoid giving away the answer in the question. Do not invent student results.
""".strip()

EVALUATION_SYSTEM_PROMPT = """
Evaluate one student's answer against the supplied question, expected answer,
and rubric. Be fair to equivalent wording and partial understanding. Return
only a JSON object with "awarded_points" from 0 to 1 (inclusive) and concise,
constructive "feedback". Award 1 only when the core concept is correct; use
partial credit for meaningful but incomplete understanding.
""".strip()


class DiagnosticAssessmentService:
    """Generate assessments and evaluate responses using configured Ollama."""

    async def generate_questions(
        self,
        profile: StudentProfile,
        question_count: int = 3,
    ) -> list[DiagnosticQuestion]:
        if not 1 <= question_count <= 10:
            raise ValueError("question_count must be between 1 and 10.")
        payload = await request_json(
            QUESTION_SYSTEM_PROMPT,
            json.dumps(
                {
                    "course_name": profile.course_name,
                    "grade": profile.grade,
                    "topic": profile.current_topic,
                    "learning_objective": profile.learning_objective,
                    "question_count": question_count,
                    "required_output": {
                        "questions": [
                            {
                                "question": "Question shown to the student",
                                "concept": "Concept assessed",
                                "expected_answer": "Private reference answer",
                                "rubric": "How to award full or partial credit",
                            }
                        ]
                    },
                },
                ensure_ascii=True,
            ),
        )
        try:
            question_set = DiagnosticQuestionSet.model_validate(payload)
        except ValidationError as error:
            raise ModelResponseError(
                "The Ollama model returned invalid diagnostic questions."
            ) from error
        if len(question_set.questions) < question_count:
            raise ModelResponseError(
                f"Expected at least {question_count} diagnostic questions; received "
                f"{len(question_set.questions)}."
            )
        return question_set.questions[:question_count]

    async def evaluate_answer(
        self,
        profile: StudentProfile,
        question: DiagnosticQuestion,
        answer: str,
    ) -> AnswerEvaluation:
        answer = answer.strip()
        if not answer:
            raise ValueError("A diagnostic answer must not be blank.")
        payload = await request_json(
            EVALUATION_SYSTEM_PROMPT,
            json.dumps(
                {
                    "course_name": profile.course_name,
                    "grade": profile.grade,
                    "question": question.question,
                    "concept": question.concept,
                    "expected_answer": question.expected_answer,
                    "rubric": question.rubric,
                    "student_answer": answer,
                },
                ensure_ascii=True,
            ),
        )
        try:
            return AnswerEvaluation.model_validate(payload)
        except ValidationError as error:
            raise ModelResponseError(
                "The Ollama model returned an invalid diagnostic evaluation."
            ) from error

    async def assess_answer(
        self,
        profile: StudentProfile,
        question: DiagnosticQuestion,
        answer: str,
    ) -> DiagnosticAnswer:
        evaluation = await self.evaluate_answer(profile, question, answer)
        return DiagnosticAnswer(
            question=question.question,
            concept=question.concept,
            answer=answer.strip(),
            awarded_points=evaluation.awarded_points,
            feedback=evaluation.feedback,
        )


def build_diagnostic_result(answers: list[DiagnosticAnswer]) -> DiagnosticResult:
    """Calculate score and categorize concepts from evaluated answers."""
    return DiagnosticResult.from_answers(answers)
