"""ADK specialized tutor agent."""

import json

from google.adk.agents import Agent
from google.adk.agents.readonly_context import ReadonlyContext
from google.adk.tools import ToolContext

from config.learning_config import (
    MAX_LEARNING_ATTEMPTS,
    TeachingStrategy,
)
from config.model_config import create_model
from learning_mcp_server.adk_toolsets import (
    create_learning_mcp_toolset,
)
from services.learning_state import (
    LEARNING_PLAN_STATE_KEY,
    MASTERY_ATTEMPT_STATE_KEY,
    SELECTED_STRATEGY_STATE_KEY,
    LearningStateService,
)
from services.tutor_service import TutorService


async def teach_current_topic(tool_context: ToolContext) -> dict[str, object]:
    plan = LearningStateService.get_learning_plan(tool_context)
    strategy_name = tool_context.state.get(
        SELECTED_STRATEGY_STATE_KEY,
        TeachingStrategy.STANDARD_EXPLANATION.value,
    )
    try:
        strategy = TeachingStrategy(strategy_name)
    except ValueError:
        strategy = TeachingStrategy.STANDARD_EXPLANATION

    weak = plan.identified_knowledge_gaps
    quiz_result = tool_context.state.get("quiz_result")
    feedback = quiz_result.get("feedback") if isinstance(quiz_result, dict) else None
    current_mastery = tool_context.state.get("current_mastery", 0)
    if not isinstance(current_mastery, (int, float)):
        current_mastery = 0
    attempt = tool_context.state.get(MASTERY_ATTEMPT_STATE_KEY, 0)
    max_attempts = MAX_LEARNING_ATTEMPTS
    remaining = max(0, max_attempts - (attempt if isinstance(attempt, int) else 0))

    explanation = await TutorService().explain(
        plan,
        strategy,
        weak,
        feedback,
        float(current_mastery),
        remaining,
    )
    return explanation.model_dump(mode="json")


def tutor_agent_instruction(context: ReadonlyContext) -> str:
    plan = context.state.get(LEARNING_PLAN_STATE_KEY)
    strategy = context.state.get(
        SELECTED_STRATEGY_STATE_KEY,
        TeachingStrategy.STANDARD_EXPLANATION.value,
    )
    return f"""
You are the specialized Tutor Agent. Call teach_current_topic once when a
teaching iteration begins. Follow the application-selected strategy exactly:
{strategy}. Teach only this learning objective and weak concepts.
Before teaching after session restoration, use get_learning_plan,
get_student_progress, and get_student_history as needed. Use persisted feedback
to contextualize the explanation, but do not modify mastery.

Validated learning plan:
{json.dumps(plan, ensure_ascii=True) if isinstance(plan, dict) else "Not available"}

Do not reveal quiz answer keys. Do not change the teaching strategy yourself.
Do not advance topics. Use the selected strategy and prior assessment feedback.
""".strip()


tutor_agent = Agent(
    model=create_model(),
    name="tutor_agent",
    description="Teaches the current learning objective using an application-selected strategy.",
    instruction=tutor_agent_instruction,
    tools=[
        teach_current_topic,
        create_learning_mcp_toolset(
            ["get_learning_plan", "get_student_progress", "get_student_history"]
        ),
    ],
)
