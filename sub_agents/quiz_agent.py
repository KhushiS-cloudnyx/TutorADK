"""ADK quiz and assessment agent."""

import json

from google.adk.agents import Agent
from google.adk.agents.readonly_context import ReadonlyContext
from google.adk.tools import LongRunningFunctionTool, ToolContext

from config.model_config import create_model
from learning_mcp_server.adk_toolsets import (
    create_learning_mcp_toolset,
)
from models.quiz import QuizQuestion
from services.learning_state import (
    QUIZ_INDEX_STATE_KEY,
    QUIZ_QUESTIONS_STATE_KEY,
    QUIZ_RESPONSES_STATE_KEY,
    QUIZ_RESULT_STATE_KEY,
    LearningStateService,
)
from services.quiz_service import QuizService


async def generate_quiz_questions(tool_context: ToolContext) -> dict[str, object]:
    plan = LearningStateService.get_learning_plan(tool_context)
    questions = await QuizService().generate_questions(plan, question_count=3)
    tool_context.state[QUIZ_QUESTIONS_STATE_KEY] = [
        question.model_dump(mode="json") for question in questions
    ]
    tool_context.state[QUIZ_INDEX_STATE_KEY] = 0
    tool_context.state[QUIZ_RESPONSES_STATE_KEY] = {}
    tool_context.state[QUIZ_RESULT_STATE_KEY] = None
    tool_context.state["mastery_assessment_pending"] = True
    return {
        "status": "quiz_ready",
        "total_questions": len(questions),
    }


def present_quiz_question(tool_context: ToolContext) -> dict[str, object]:
    questions_data = tool_context.state.get(QUIZ_QUESTIONS_STATE_KEY)
    index = tool_context.state.get(QUIZ_INDEX_STATE_KEY, 0)
    if not isinstance(questions_data, list) or not isinstance(index, int):
        raise ValueError("Generate the quiz before presenting questions.")
    if index >= len(questions_data):
        return {"status": "awaiting_evaluation"}
    question = QuizQuestion.model_validate(questions_data[index])
    return {
        "status": "quiz_question",
        "question_number": index + 1,
        "total_questions": len(questions_data),
        "question": question.student_view(),
    }


present_quiz_question_tool = LongRunningFunctionTool(func=present_quiz_question)


async def submit_quiz_answer(
    answer: str,
    tool_context: ToolContext,
) -> dict[str, object]:
    questions_data = tool_context.state.get(QUIZ_QUESTIONS_STATE_KEY)
    index = tool_context.state.get(QUIZ_INDEX_STATE_KEY)
    responses = tool_context.state.get(QUIZ_RESPONSES_STATE_KEY)
    if not isinstance(questions_data, list) or not isinstance(index, int):
        raise ValueError("Generate the quiz before submitting an answer.")
    if not isinstance(responses, dict):
        raise ValueError("Quiz responses are missing from session state.")
    if not answer.strip():
        raise ValueError("A quiz answer must not be blank.")
    if index >= len(questions_data):
        raise ValueError("This quiz is already complete.")

    question = QuizQuestion.model_validate(questions_data[index])
    responses[question.question_id] = answer.strip()
    tool_context.state[QUIZ_RESPONSES_STATE_KEY] = responses
    next_index = index + 1
    tool_context.state[QUIZ_INDEX_STATE_KEY] = next_index

    if next_index < len(questions_data):
        next_question = QuizQuestion.model_validate(questions_data[next_index])
        return {
            "status": "next_question",
            "question_number": next_index + 1,
            "total_questions": len(questions_data),
            "question": next_question.student_view(),
        }

    plan = LearningStateService.get_learning_plan(tool_context)
    attempt = tool_context.state.get("mastery_attempt_count", 0)
    attempt_number = (attempt if isinstance(attempt, int) else 0) + 1
    result = await QuizService().evaluate_answers(
        student_id=plan.student_id,
        topic=plan.current_topic,
        attempt_number=attempt_number,
        questions=[
            QuizQuestion.model_validate(item) for item in questions_data
        ],
        answers=responses,
    )
    tool_context.state[QUIZ_RESULT_STATE_KEY] = result.model_dump(mode="json")
    return {
        "status": "assessment_complete",
        "attempt_number": attempt_number,
        "score_percentage": result.score_percentage,
        "identified_weaknesses": result.identified_weaknesses,
    }


def quiz_agent_instruction(context: ReadonlyContext) -> str:
    plan = context.state.get("learning_plan")
    questions = context.state.get(QUIZ_QUESTIONS_STATE_KEY)
    index = context.state.get(QUIZ_INDEX_STATE_KEY, 0)
    return f"""
You are the Quiz and Assessment Agent. Before presenting questions, call
generate_quiz_questions if no quiz exists. Then call the present_quiz_question
tool once to show the current question. Never reveal expected_answer.

Keep the answer key private. Student answers are collected through
submit_quiz_answer. When the assessment is complete, do not score again.
Use get_student_progress and get_student_history to avoid repeating completed
attempts and to target persistent weaknesses. The deterministic mastery
controller persists completed assessments atomically.

Learning plan:
{json.dumps(plan, ensure_ascii=True) if isinstance(plan, dict) else "Not available"}
Quiz exists: {isinstance(questions, list)}
Current question index: {index}
""".strip()


quiz_agent = Agent(
    model=create_model(),
    name="quiz_agent",
    description="Generates and presents topic-specific quizzes and evaluates submissions.",
    instruction=quiz_agent_instruction,
    tools=[
        generate_quiz_questions,
        present_quiz_question_tool,
        submit_quiz_answer,
        create_learning_mcp_toolset(
            ["get_student_progress", "get_student_history"]
        ),
    ],
)
