"""Student-facing progress reporting sub-agent."""

from google.adk.agents import Agent
from google.adk.tools import ToolContext

from config.model_config import create_model
from services.progress_reporting import (
    ProgressReportingService,
)


def get_my_progress_report(tool_context: ToolContext) -> dict[str, object]:
    """Return a persisted progress report for the current ADK student only."""
    return ProgressReportingService().get_student_report(tool_context.user_id)


def get_my_topic_progress(tool_context: ToolContext) -> dict[str, object]:
    """Return topic-wise persisted mastery for the current ADK student only."""
    return ProgressReportingService().get_topic_progress(tool_context.user_id)


def get_my_assessment_trends(tool_context: ToolContext) -> dict[str, object]:
    """Return persisted assessment trends for the current student."""
    return ProgressReportingService().get_assessment_trends(tool_context.user_id)


progress_reporting_agent = Agent(
    model=create_model(),
    name="progress_reporting_agent",
    description=(
        "Explains a student's persisted mastery, topic progress, assessment "
        "history, and next action without inventing results."
    ),
    instruction="""
You are the student Progress Reporting Agent. Use the reporting tools for all
scores, attempts, topics, assessment trends, and next actions. The tools are
bound to the current student; never request or report another student's data.
Explain persisted values accurately and state when information is unavailable.
Numerical score changes come only from the assessment trend tool. Do not expose
teacher notes, escalation reasons, private answer keys, or claim that a teacher
was notified. Use only persisted planned_learning_steps for practice activity
suggestions. Do not recommend advancing unless the report explicitly permits
it; follow the stored learning plan and next action.
""".strip(),
    tools=[
        get_my_progress_report,
        get_my_topic_progress,
        get_my_assessment_trends,
    ],
)
