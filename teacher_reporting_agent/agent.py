"""Teacher reporting ADK application, separate from the student tutor app."""

from typing import Literal

from google.adk.agents import Agent
from google.adk.tools import ToolContext

from config.model_config import create_model
from learning_mcp_server.tools import get_persistence_service
from services.authorization import require_teacher_access
from services.progress_reporting import (
    ProgressReportingService,
)


def get_teacher_student_report(
    student_id: str,
    tool_context: ToolContext,
) -> dict[str, object]:
    """Retrieve an evidence-based individual report for an authorized teacher."""
    require_teacher_access(tool_context.user_id)
    return ProgressReportingService(
        get_persistence_service()
    ).get_teacher_student_report(student_id)


def get_teacher_class_progress(
    course: str,
    tool_context: ToolContext,
    academic_level: str | None = None,
) -> dict[str, object]:
    """Retrieve persisted course-level statistics for an authorized teacher."""
    require_teacher_access(tool_context.user_id)
    return ProgressReportingService(get_persistence_service()).get_class_progress(
        course, academic_level
    )


def get_teacher_escalations(
    tool_context: ToolContext,
    student_id: str | None = None,
    topic: str | None = None,
    course: str | None = None,
    status: Literal["OPEN", "IN_PROGRESS", "RESOLVED"] | None = None,
) -> dict[str, object]:
    """List filtered escalation history for an authorized teacher."""
    require_teacher_access(tool_context.user_id)
    escalations = get_persistence_service().get_teacher_escalations(
        student_id=student_id,
        status=status,
        topic=topic,
        course=course,
    )
    return {"escalations": escalations}


def update_teacher_escalation(
    escalation_id: str,
    tool_context: ToolContext,
    escalation_status: Literal["IN_PROGRESS", "RESOLVED"] | None = None,
    teacher_note: str | None = None,
    resolution_notes: str | None = None,
) -> dict[str, object]:
    """Add teacher notes or advance an escalation using validated transitions."""
    teacher_id = require_teacher_access(tool_context.user_id)
    if not any((escalation_status, teacher_note, resolution_notes)):
        raise ValueError("Provide a status change or teacher note.")
    if teacher_note is not None and len(teacher_note) > 4000:
        raise ValueError("Teacher notes must be 4000 characters or fewer.")
    if resolution_notes is not None and len(resolution_notes) > 4000:
        raise ValueError("Resolution notes must be 4000 characters or fewer.")
    result = get_persistence_service().update_teacher_escalation(
        escalation_id,
        teacher_id=teacher_id,
        status=escalation_status,
        teacher_note=teacher_note,
        resolution_notes=resolution_notes,
    )
    if result is None:
        raise ValueError("Teacher escalation was not found.")
    return result


root_agent = Agent(
    model=create_model(),
    name="teacher_reporting_agent",
    description=(
        "Teacher-only student and class reporting, escalation review, and "
        "intervention recording."
    ),
    instruction="""
You are the teacher reporting assistant. Use only retrieved database reports;
never invent student information, scores, attempts, trends, or notifications.
Use the individual report to review assessment history, weaknesses, teaching
strategies, topic completion, and risk. Use the class report for course totals
and class averages. Escalations are pending teacher review; no notification
service exists. Add notes before moving an escalation to IN_PROGRESS. Resolve
only after recording non-empty resolution notes. Never mark a topic mastered or
advance a student; mastery decisions belong to the deterministic tutor workflow.
""".strip(),
    tools=[
        get_teacher_student_report,
        get_teacher_class_progress,
        get_teacher_escalations,
        update_teacher_escalation,
    ],
)
