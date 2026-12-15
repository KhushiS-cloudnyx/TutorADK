from agent import root_agent


def test_root_agent_configuration():
    assert root_agent.name == "learning_tutor_agent"
    assert root_agent.description == "Personalized learning assistant."
    assert "course and topic" in " ".join(root_agent.instruction.split())
    assert root_agent.model is not None
    assert [agent.name for agent in root_agent.sub_agents] == [
        "curriculum_planner_agent",
        "adaptive_learning_loop",
        "progress_reporting_agent",
    ]


def test_agent_is_discoverable_from_project_root():
    import agent

    assert agent.root_agent is root_agent


def test_instructions_cover_greeting_and_learning_workflow():
    instruction = root_agent.instruction.lower()

    assert "greet" in instruction
    assert "examples" in instruction
    assert "progress" in instruction
