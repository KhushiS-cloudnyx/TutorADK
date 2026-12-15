"""Actual Google ADK LoopAgent for adaptive tutoring."""

from google.adk.agents import LoopAgent

from config.learning_config import MAX_LEARNING_ATTEMPTS
from sub_agents.mastery_controller import mastery_controller_agent
from sub_agents.quiz_agent import quiz_agent
from sub_agents.tutor_agent import tutor_agent


adaptive_learning_loop = LoopAgent(
    name="adaptive_learning_loop",
    description="Adaptive tutor, quiz, mastery evaluation, and reteaching loop.",
    sub_agents=[
        tutor_agent,
        quiz_agent,
        mastery_controller_agent,
    ],
    max_iterations=MAX_LEARNING_ATTEMPTS,
)
