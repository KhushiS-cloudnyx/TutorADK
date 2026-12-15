"""Evaluate the adaptive tutor with fixed replies or the local Ollama model."""

import asyncio
import json
import os
import re
from types import SimpleNamespace

import pytest

from config.learning_config import MAX_LEARNING_ATTEMPTS, TeachingStrategy
from models.curriculum import CurriculumPlan
from services.learning_state import (
    LEARNING_PLAN_STATE_KEY,
    MASTERY_ATTEMPT_STATE_KEY,
    QUIZ_RESULT_STATE_KEY,
    SELECTED_STRATEGY_STATE_KEY,
)
from services.ollama_service import verify_ollama_model
from sub_agents.tutor_agent import teach_current_topic


@pytest.mark.parametrize(
    "course,grade,topic,objective,gap,feedback,strategy,attempt,expected,explanation,question",
    [
        pytest.param(
            "Math", "Grade 5", "Adding fractions",
            "Show why 1/2 + 1/4 equals 3/4 using equivalent fractions.",
            "Common denominators and equivalent fractions",
            "The student added the numerators and the denominators separately.",
            TeachingStrategy.WORKED_EXAMPLE, 1,
            (r"common denominator|same denominator", r"2\s*/\s*4", r"3\s*/\s*4"),
            "Think of one pizza cut into four equal slices. Half the pizza is two slices, "
            "so 1/2 = 2/4. Now both fractions have a common denominator. Two fourths plus "
            "one fourth makes three fourths: 2/4 + 1/4 = 3/4.",
            "Why does the denominator stay at 4 when you add the slices?",
            id="fractions-worked-example",
        ),
        pytest.param(
            "Algebra", "Grade 8", "Linear equations",
            "Give a complete worked solution for 3x + 5 = 20. Show the subtraction "
            "step and the division step on both sides, then state the final value of x.",
            "Keeping equations balanced with inverse operations",
            "The student subtracted 5 from the left side only.",
            TeachingStrategy.WORKED_EXAMPLE, 1,
            (r"subtract", r"both sides", r"divid", r"x\s*=\s*5"),
            "Subtract 5 from both sides of 3x + 5 = 20 to get 3x = 15. Divide both "
            "sides by 3 to get x = 5. Doing the same thing to both sides keeps the "
            "equation balanced. Check by substituting 5: 3(5) + 5 = 20.",
            "What would the two sides become if you subtracted 5 only from the left?",
            id="algebra-balanced-equation",
        ),
        pytest.param(
            "Earth Science", "Grade 4", "The water cycle",
            "Draw a short text diagram with arrows showing evaporation, condensation, and precipitation.",
            "The difference between evaporation and condensation",
            "The student mixed up water vapor rising and cloud droplets forming.",
            TeachingStrategy.VISUAL_EXPLANATION, 2,
            (r"evaporat", r"condens", r"precipitat", r"(?:-+>|=+>|[→↓↑⟶⟹]|\bv\s*\n)"),
            "Puddle -> evaporation (liquid becomes water vapor) -> condensation "
            "(vapor cools into tiny cloud droplets) -> precipitation (water falls as rain or snow).",
            "Which step turns water vapor into tiny droplets?",
            id="water-cycle-visual",
        ),
        pytest.param(
            "Science", "Grade 6", "Parallel circuits",
            "Use different roads as an analogy for why one bulb can stay lit when another bulb in a parallel circuit goes out.",
            "Each parallel branch has its own path for current",
            "The student thought a broken bulb would open every path.",
            TeachingStrategy.SIMPLER_ANALOGY, 3,
            (r"road|lane|route", r"path|branch", r"bulb", r"current|electricity"),
            "Imagine two roads connecting the same places. Closing one road leaves "
            "the other open. In a parallel circuit, a failed bulb can open its own "
            "branch while current still flows through the complete path to the other bulb.",
            "What happens to the second bulb if its own branch opens too?",
            id="circuits-road-analogy",
        ),
        pytest.param(
            "Biology", "Grade 10", "Photosynthesis",
            "Explain how stomata admit carbon dioxide and how closing them can slow photosynthesis.",
            "Leaves take in carbon dioxide through stomata",
            None, TeachingStrategy.STANDARD_EXPLANATION, 0,
            (r"stomata", r"carbon dioxide|co2|co₂", r"clos", r"slow|reduc|decreas|less|limit"),
            "Stomata are tiny pores in a leaf. When they open, carbon dioxide diffuses "
            "into the leaf, where it can be used to make sugars during photosynthesis. "
            "When they close, less carbon dioxide enters, which can slow photosynthesis even in bright light.",
            "Why might a leaf make sugar more slowly on a bright day if its stomata close?",
            id="photosynthesis-stomata",
        ),
    ],
)
def test_tutor_reply(
    course, grade, topic, objective, gap, feedback, strategy, attempt, expected,
    explanation, question, monkeypatch,
):
    plan = CurriculumPlan(
        student_id="live-eval-student",
        course_name=course,
        grade=grade,
        current_topic=topic,
        learning_objective=objective,
        diagnostic_score=60,
        identified_knowledge_gaps=[gap],
        concepts_understood=[],
        target_mastery=80,
        recommended_strategy=strategy.value,
        planned_learning_steps=[{"title": f"Review {topic}", "description": objective, "concept": gap}],
        next_planned_action=objective,
    )
    context = SimpleNamespace(state={
        LEARNING_PLAN_STATE_KEY: plan.model_dump(mode="json"),
        SELECTED_STRATEGY_STATE_KEY: strategy.value,
        MASTERY_ATTEMPT_STATE_KEY: attempt,
        QUIZ_RESULT_STATE_KEY: {"feedback": feedback} if feedback else None,
        "current_mastery": 60,
    })

    reference_reply = {
        "explanation": explanation,
        "key_concepts": [gap],
        "check_for_understanding": question,
    }

    async def fixed_completion(*, messages, response_format, **_kwargs):
        payload = json.loads(messages[-1]["content"])
        assert response_format == {"type": "json_object"}
        assert payload["course_name"] == course
        assert payload["topic"] == topic
        assert payload["grade"] == grade
        assert payload["learning_objective"] == objective
        assert payload["weak_concepts"] == [gap]
        assert payload["teaching_strategy"] == strategy.value
        assert payload["previous_assessment_feedback"] == feedback
        assert payload["current_mastery"] == 60
        assert payload["remaining_attempts"] == max(0, MAX_LEARNING_ATTEMPTS - attempt)
        message = SimpleNamespace(content=json.dumps(reference_reply))
        return SimpleNamespace(choices=[SimpleNamespace(message=message)])

    live_model = os.getenv("RUN_OLLAMA_INTEGRATION_TESTS") == "1"
    if live_model:
        verify_ollama_model()
    else:
        monkeypatch.setattr(
            "services.structured_llm.acompletion", fixed_completion,
        )

    reply = asyncio.run(teach_current_topic(context))

    print(json.dumps(reply, indent=2, ensure_ascii=False), flush=True)
    if not live_model:
        assert reply == reference_reply
    for pattern in expected:
        assert re.search(pattern, reply["explanation"], re.IGNORECASE), pattern
    assert reply["check_for_understanding"].strip().endswith("?")
