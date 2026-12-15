"""ADK root agent for the Personalized Learning Tutor."""

from google.adk.agents import Agent

from config.model_config import create_model
from learning_mcp_server.adk_toolsets import (
    create_learning_mcp_toolset,
)
from prompts.tutor_instructions import TUTOR_INSTRUCTIONS
from services.student_workflow import (
    save_student_profile,
    start_diagnostic,
    start_adaptive_learning_loop,
    restore_student_learning_state,
    submit_diagnostic_answer,
    submit_adaptive_quiz_answer,
)
from sub_agents.curriculum_planner import (
    curriculum_planner_agent,
)
from sub_agents.progress_reporting_agent import (
    progress_reporting_agent,
)
from services.learning_loop import adaptive_learning_loop

root_agent = Agent(
    model=create_model(),
    name="learning_tutor_agent",
    description="Personalized learning assistant.",
    instruction=TUTOR_INSTRUCTIONS,
    tools=[
        save_student_profile,
        start_diagnostic,
        submit_diagnostic_answer,
        start_adaptive_learning_loop,
        submit_adaptive_quiz_answer,
        restore_student_learning_state,
        create_learning_mcp_toolset(
            [
                "get_student_profile",
                "get_student_progress",
                "get_learning_plan",
            ]
        ),
    ],
    sub_agents=[
        curriculum_planner_agent,
        adaptive_learning_loop,
        progress_reporting_agent,
    ],
)
