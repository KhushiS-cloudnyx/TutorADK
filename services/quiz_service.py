"""LLM-assisted quiz generation and deterministic quiz evaluation."""

import json
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from config.learning_config import TeachingStrategy
from models.curriculum import CurriculumPlan
from models.quiz import (
    AssessmentResult,
    ConceptResult,
    QuizQuestion,
)
from services.structured_llm import (
    ModelResponseError,
    request_json,
)


class QuizQuestionSet(BaseModel):
    model_config = ConfigDict(extra="forbid")
    questions: list[QuizQuestion] = Field(min_length=1, max_length=8)


QUIZ_GENERATION_PROMPT = """
Generate topic-specific quiz questions for a student. Use the learning
objective and identified weaknesses. Mix multiple-choice and short-answer
questions when possible. Do not reveal or fabricate student answers. Return
only a JSON object with a "questions" array. Each question must include
"question_id", "question", "question_type", "options", "expected_answer",
"concept_tested", and "difficulty". Multiple-choice "options" must contain the
correct answer; short-answer options must be an empty array.
""".strip()

SHORT_ANSWER_PROMPT = """
Evaluate a short-answer response against the private expected answer and a
fair grading rubric. Return only a JSON object with "correct" and "feedback".
Use true only when the core concept is clearly correct. Partial understanding
is false and should receive constructive feedback.
""".strip()


class QuizService:
    async def generate_questions(
        self,
        plan: CurriculumPlan,
        weak_concepts: list[str] | None = None,
        question_count: int = 3,
    ) -> list[QuizQuestion]:
        if not 1 <= question_count <= 8:
            raise ValueError("question_count must be between 1 and 8.")
        payload = await request_json(
            QUIZ_GENERATION_PROMPT,
            json.dumps(
                {
                    "topic": plan.current_topic,
                    "learning_objective": plan.learning_objective,
                    "identified_knowledge_gaps": weak_concepts
                    or plan.identified_knowledge_gaps,
                    "question_count": question_count,
                },
                ensure_ascii=True,
            ),
        )
        try:
            question_set = QuizQuestionSet.model_validate(payload)
        except ValidationError as error:
            raise ModelResponseError(
                "The Ollama model returned invalid quiz questions."
            ) from error
        if len(question_set.questions) < question_count:
            raise ModelResponseError(
                f"Expected at least {question_count} quiz questions."
            )
        return question_set.questions[:question_count]

    async def evaluate_answers(
        self,
        student_id: str,
        topic: str,
        attempt_number: int,
        questions: list[QuizQuestion],
        answers: dict[str, str],
    ) -> AssessmentResult:
        if set(answers) != {question.question_id for question in questions}:
            raise ValueError("Answers must exactly match the submitted quiz questions.")

        concept_results: list[ConceptResult] = []
        weaknesses: list[str] = []
        correct_answers = 0

        for question in questions:
            submitted = answers[question.question_id].strip()
            if not submitted:
                raise ValueError("A quiz answer must not be blank.")

            if question.question_type == "multiple_choice":
                correct = submitted.strip().casefold() == (
                    question.expected_answer.strip().casefold()
                )
                feedback = (
                    "Correct."
                    if correct
                    else f"The correct answer is: {question.expected_answer}"
                )
            else:
                evaluation = await self._evaluate_short_answer(question, submitted)
                correct = evaluation["correct"]
                feedback = evaluation["feedback"]

            if correct:
                correct_answers += 1
            else:
                if question.concept_tested not in weaknesses:
                    weaknesses.append(question.concept_tested)
            concept_results.append(
                ConceptResult(
                    concept=question.concept_tested,
                    correct=correct,
                    feedback=feedback,
                )
            )

        score = round(correct_answers / len(questions) * 100, 1)
        feedback = (
            f"You answered {correct_answers} of {len(questions)} questions correctly."
        )
        return AssessmentResult(
            student_id=student_id,
            topic=topic,
            attempt_number=attempt_number,
            total_questions=len(questions),
            correct_answers=correct_answers,
            score_percentage=score,
            concept_results=concept_results,
            identified_weaknesses=weaknesses,
            feedback=feedback,
            recommended_strategy=TeachingStrategy.STANDARD_EXPLANATION,
            assessment_status="PENDING_MASTERY",
        )

    async def _evaluate_short_answer(
        self,
        question: QuizQuestion,
        submitted_answer: str,
    ) -> dict[str, object]:
        payload = await request_json(
            SHORT_ANSWER_PROMPT,
            json.dumps(
                {
                    "question": question.question,
                    "expected_answer": question.expected_answer,
                    "concept_tested": question.concept_tested,
                    "student_answer": submitted_answer,
                },
                ensure_ascii=True,
            ),
        )
        correct = payload.get("correct")
        feedback = payload.get("feedback")
        if not isinstance(correct, bool) or not isinstance(feedback, str):
            raise ModelResponseError(
                "The Ollama model returned an invalid short-answer evaluation."
            )
        if not feedback.strip():
            raise ModelResponseError("The short-answer feedback must not be empty.")
        return {"correct": correct, "feedback": feedback.strip()}


def make_assessment_id(student_id: str, topic: str, attempt_number: int) -> str:
    return f"{student_id}:{topic}:{attempt_number}"
