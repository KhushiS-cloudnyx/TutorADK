"""Structured curriculum planning sub-agent."""

import json

from google.adk.agents import Agent
from google.adk.agents.readonly_context import ReadonlyContext
from google.adk.tools import ToolContext

from config.model_config import create_model
from learning_mcp_server.adk_toolsets import (
    create_learning_mcp_toolset,
)
from services.learning_state import (
    LearningStateService,
)
from services.curriculum_planning import (
    CurriculumPlannerService,
)
from services.persistence_service import PersistenceService


def curriculum_planner_instruction(context: ReadonlyContext) -> str:
    """Build planner context from validated data in this ADK session."""
    profile = LearningStateService.get_profile(context)
    diagnostic = LearningStateService.get_diagnostic_result(context)
    return f"""
You are the Curriculum Planner Agent. Create a practical, personalized learning
path based on the student's profile and completed diagnostic assessment.
Recommend strategies matched to the student's grade and objective. Prioritize
identified gaps while building on concepts already understood. Provide
sequential, actionable learning steps and a concrete next action. Do not claim
to save progress outside this session. Call create_personalized_learning_plan
to generate and validate the structured plan, then clearly present that plan.
Use get_student_profile and get_student_history when prior persisted context is
needed. Treat the current session's validated profile as the identity reference.

Student profile:
{json.dumps(profile.model_dump(mode="json"), ensure_ascii=True)}

Diagnostic results:
{json.dumps(diagnostic.model_dump(mode="json"), ensure_ascii=True)}
""".strip()


async def create_personalized_learning_plan(
    tool_context: ToolContext,
) -> dict[str, object]:
    """Generate a validated plan from this session's profile and diagnosis."""
    profile = LearningStateService.get_profile(tool_context)
    diagnostic = LearningStateService.get_diagnostic_result(tool_context)
    plan = await CurriculumPlannerService().generate_plan(profile, diagnostic)
    LearningStateService.save_learning_plan(plan, tool_context)
    PersistenceService().save_learning_plan(plan, diagnostic.score_percentage)
    return plan.model_dump(mode="json")


curriculum_planner_agent = Agent(
    model=create_model(),
    name="curriculum_planner_agent",
    description=(
        "Analyzes a student's profile and diagnostic results to create a "
        "personalized, structured learning plan."
    ),
    instruction=curriculum_planner_instruction,
    tools=[
        create_personalized_learning_plan,
        create_learning_mcp_toolset(
            ["get_student_profile", "get_student_history", "get_learning_plan"]
        ),
    ],
)
