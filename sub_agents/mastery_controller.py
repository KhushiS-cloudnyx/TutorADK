"""Mastery evaluation sub-agent used by the actual ADK loop."""

import json

from google.adk.agents import Agent
from google.adk.agents.readonly_context import ReadonlyContext
from google.adk.tools import ToolContext

from config.model_config import create_model
from learning_mcp_server.adk_toolsets import (
    create_learning_mcp_toolset,
)
from models.quiz import AssessmentResult
from services.learning_state import QUIZ_RESULT_STATE_KEY
from services.mastery_service import MasteryService


def evaluate_and_control_loop(tool_context: ToolContext) -> dict[str, object]:
    result_data = tool_context.state.get(QUIZ_RESULT_STATE_KEY)
    if not isinstance(result_data, dict):
        return {"status": "waiting_for_assessment"}

    if tool_context.state.get("mastery_assessment_pending") is False:
        return {"status": "assessment_already_processed"}

    assessment = AssessmentResult.model_validate(result_data)
    transition = MasteryService().evaluate(assessment, tool_context)
    tool_context.state["mastery_assessment_pending"] = False

    if transition.terminal:
        tool_context.actions.escalate = True
        tool_context.actions.skip_summarization = True
    return transition.model_dump(mode="json")


def mastery_controller_instruction(context: ReadonlyContext) -> str:
    result = context.state.get(QUIZ_RESULT_STATE_KEY)
    pending = context.state.get("mastery_assessment_pending")
    return f"""
You are the Mastery Evaluation Controller. Call evaluate_and_control_loop after
a completed assessment. You must not score or change the assessment yourself.
The service applies target mastery, attempt limits, duplicate protection,
deterministic strategy selection, and loop termination.
Use get_student_progress to compare durable state when resuming. Persisted
mastery, assessment history, and teacher escalation are committed atomically
by the deterministic service.

Assessment result:
{json.dumps(result, ensure_ascii=True) if isinstance(result, dict) else "No assessment"}
Pending: {pending}
""".strip()


mastery_controller_agent = Agent(
    model=create_model(),
    name="mastery_controller",
    description="Deterministically updates mastery and terminates the learning loop when required.",
    instruction=mastery_controller_instruction,
    tools=[
        evaluate_and_control_loop,
        create_learning_mcp_toolset(
            [
                "get_student_progress",
                "get_student_history",
            ]
        ),
    ],
)
