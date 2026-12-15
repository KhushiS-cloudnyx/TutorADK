import asyncio

from google.adk.agents import Agent
from google.adk.models.base_llm import BaseLlm
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types
from pydantic import PrivateAttr

from learning_mcp_server.adk_toolsets import (
    create_learning_mcp_toolset,
)
from agent import root_agent
from models.student_profile import StudentProfile


class ToolCallingModel(BaseLlm):
    _responses: list[types.Part] = PrivateAttr()

    def __init__(self):
        super().__init__(model="test-model")
        self._responses = [
            types.Part(
                function_call=types.FunctionCall(
                    name="get_student_profile",
                    args={"student_id": "mcp-adk-student"},
                )
            ),
            types.Part(text="I retrieved your saved profile from the learning database."),
        ]

    async def generate_content_async(
        self, llm_request: LlmRequest, stream: bool = False
    ):
        del llm_request, stream
        yield LlmResponse(
            content=types.Content(role="model", parts=[self._responses.pop(0)]),
            turnComplete=True,
        )


def test_adk_discovers_and_invokes_mcp_profile_tool(
    persistence_service, db_engine, monkeypatch
):
    persistence_service.save_student_profile(
        StudentProfile(
            student_id="mcp-adk-student",
            student_name="Alex",
            course_name="Algebra II",
            grade="Grade 10",
            current_topic="Quadratics",
            learning_objective="Solve quadratic equations.",
        )
    )
    monkeypatch.setenv("DATABASE_URL", db_engine.url.render_as_string(hide_password=False))

    async def run():
        toolset = create_learning_mcp_toolset(
            [
                "get_student_profile",
                "get_student_progress",
                "update_student_mastery",
                "save_assessment_result",
                "get_learning_plan",
                "update_learning_plan",
                "get_student_history",
                "create_teacher_escalation",
                "get_teacher_escalations",
                "get_topic_wise_progress",
                "get_class_progress",
                "update_teacher_escalation",
                "get_assessment_trends",
                "get_teacher_student_report",
            ]
        )
        tools = await toolset.get_tools()
        assert {tool.name for tool in tools} == {
            "get_student_profile",
            "get_student_progress",
            "update_student_mastery",
            "save_assessment_result",
            "get_learning_plan",
            "update_learning_plan",
            "get_student_history",
            "create_teacher_escalation",
            "get_teacher_escalations",
            "get_topic_wise_progress",
            "get_class_progress",
            "update_teacher_escalation",
            "get_assessment_trends",
            "get_teacher_student_report",
        }
        agent = Agent(
            name="mcp_integration_agent",
            model=ToolCallingModel(),
            description="Test ADK MCP integration.",
            instruction="Use the get_student_profile tool, then summarize the result.",
            tools=[toolset],
        )
        service = InMemorySessionService()
        session = await service.create_session(
            app_name="mcp-test",
            user_id="mcp-adk-student",
            session_id="mcp-adk-session",
        )
        runner = Runner(
            agent=agent,
            app_name="mcp-test",
            session_service=service,
        )
        events = [
            event
            async for event in runner.run_async(
                user_id="mcp-adk-student",
                session_id=session.id,
                new_message=types.Content(
                    role="user",
                    parts=[types.Part(text="Retrieve my profile.")],
                ),
            )
        ]
        assert any(
            event.content
            and event.content.parts
            and any(
                "retrieved your saved profile" in (part.text or "").lower()
                for part in event.content.parts
            )
            for event in events
        )
        await toolset.close()

    asyncio.run(run())
    from google.adk.tools.mcp_tool import McpToolset

    assert any(isinstance(tool, McpToolset) for tool in root_agent.tools)
