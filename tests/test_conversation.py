import asyncio

from google.adk.agents import Agent
from google.adk.models.base_llm import BaseLlm
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types
from pydantic import PrivateAttr

from prompts.tutor_instructions import TUTOR_INSTRUCTIONS
from services.learning_state import PROFILE_STATE_KEY
from services.student_workflow import save_student_profile

APP_NAME = "learning_tutor_agent"
USER_ID = "test_student"


class FakeLlm(BaseLlm):
    """Small deterministic model for isolated ADK runner tests."""

    _replies: list[str | types.Part] = PrivateAttr()
    _requests: list[LlmRequest] = PrivateAttr(default_factory=list)

    def __init__(self, replies: list[str | types.Part]):
        super().__init__(model="test-model")
        self._replies = replies

    async def generate_content_async(
        self, llm_request: LlmRequest, stream: bool = False
    ):
        self._requests.append(llm_request)
        reply = self._replies.pop(0)
        yield LlmResponse(
            content=types.Content(
                role="model",
                parts=[reply if isinstance(reply, types.Part) else types.Part(text=reply)],
            ),
            turnComplete=True,
        )


async def send_message(
    runner: Runner,
    session_id: str,
    message: str,
) -> str:
    events = [
        event
        async for event in runner.run_async(
            user_id=USER_ID,
            session_id=session_id,
            new_message=types.Content(
                role="user",
                parts=[types.Part(text=message)],
            ),
        )
    ]
    return "\n".join(
        part.text
        for event in events
        if event.author == APP_NAME and event.content and event.content.parts
        for part in event.content.parts
        if part.text
    )


def create_test_runner(replies: list[str | types.Part], tools=None):
    fake_model = FakeLlm(replies)
    test_agent = Agent(
        name=APP_NAME,
        model=fake_model,
        description="Test tutor.",
        instruction=TUTOR_INSTRUCTIONS,
        tools=tools or [],
    )
    session_service = InMemorySessionService()
    runner = Runner(
        agent=test_agent,
        app_name=APP_NAME,
        session_service=session_service,
    )
    return fake_model, session_service, runner


def test_basic_conversation_uses_agent_response():
    async def run_test():
        _, session_service, runner = create_test_runner(
            ["Hello! Which course and topic would you like to learn?"]
        )
        await session_service.create_session(
            app_name=APP_NAME,
            user_id=USER_ID,
            session_id="basic-conversation",
        )

        response = await send_message(
            runner, "basic-conversation", "Hi, I want to study biology."
        )
        assert "course and topic" in response

    asyncio.run(run_test())


def test_student_profile_survives_multiple_session_turns():
    async def run_test():
        fake_model, session_service, runner = create_test_runner(
            [
                types.Part(
                    function_call=types.FunctionCall(
                        name="save_student_profile",
                        args={
                            "student_name": "Maya Chen",
                            "course_name": "Biology",
                            "grade": "Grade 10",
                            "current_topic": "Photosynthesis",
                            "learning_objective": "Explain how plants use light.",
                        },
                    )
                ),
                "I saved your Biology profile and we can continue with photosynthesis.",
                "You are studying photosynthesis for Grade 10 Biology.",
            ],
            tools=[save_student_profile],
        )
        session_id = "student-profile-continuity"
        await session_service.create_session(
            app_name=APP_NAME,
            user_id=USER_ID,
            session_id=session_id,
        )

        first_response = await send_message(runner, session_id, "I am Maya.")
        second_response = await send_message(
            runner, session_id, "What course and topic am I learning?"
        )
        session = await session_service.get_session(
            app_name=APP_NAME,
            user_id=USER_ID,
            session_id=session_id,
        )

        assert "Biology" in first_response
        assert "photosynthesis" in second_response
        assert session is not None
        assert session.state[PROFILE_STATE_KEY]["student_name"] == "Maya Chen"
        assert any(
            "I am Maya." in (part.text or "")
            for content in fake_model._requests[1].contents
            for part in content.parts or []
        )

    asyncio.run(run_test())


def test_session_continuity_keeps_prior_messages():
    async def run_test():
        fake_model, session_service, runner = create_test_runner(
            [
                "Photosynthesis converts light energy into chemical energy.",
                "As we discussed, photosynthesis stores light energy as chemical energy.",
            ]
        )
        await session_service.create_session(
            app_name=APP_NAME,
            user_id=USER_ID,
            session_id="continuous-conversation",
        )

        first_response = await send_message(
            runner,
            "continuous-conversation",
            "I am learning biology. Explain photosynthesis.",
        )
        second_response = await send_message(
            runner,
            "continuous-conversation",
            "What is the key idea from your last explanation?",
        )

        assert "Photosynthesis" in first_response
        assert "As we discussed" in second_response
        previous_turn_text = [
            part.text
            for content in fake_model._requests[1].contents
            for part in content.parts or []
            if part.text
        ]
        assert any("Explain photosynthesis" in text for text in previous_turn_text)
        assert any("Photosynthesis converts" in text for text in previous_turn_text)

    asyncio.run(run_test())
