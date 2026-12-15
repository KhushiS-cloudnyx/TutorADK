"""Central configuration for MVP 3 adaptive learning."""

from enum import StrEnum
import os
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(PROJECT_ROOT / ".env", override=False)


DEFAULT_TARGET_MASTERY = int(os.getenv("TARGET_MASTERY", "80"))
MAX_LEARNING_ATTEMPTS = int(os.getenv("MAX_LEARNING_ATTEMPTS", "4"))

if not 1 <= DEFAULT_TARGET_MASTERY <= 100:
    raise ValueError("TARGET_MASTERY must be between 1 and 100.")
if not 1 <= MAX_LEARNING_ATTEMPTS <= 20:
    raise ValueError("MAX_LEARNING_ATTEMPTS must be between 1 and 20.")


class TeachingStrategy(StrEnum):
    STANDARD_EXPLANATION = "STANDARD_EXPLANATION"
    WORKED_EXAMPLE = "WORKED_EXAMPLE"
    VISUAL_EXPLANATION = "VISUAL_EXPLANATION"
    SIMPLER_ANALOGY = "SIMPLER_ANALOGY"
    NEEDS_TEACHER = "NEEDS_TEACHER"


class MasteryStatus(StrEnum):
    NOT_STARTED = "NOT_STARTED"
    IN_PROGRESS = "IN_PROGRESS"
    IN_REMEDIATION = "IN_REMEDIATION"
    MASTERED = "MASTERED"
    NEEDS_TEACHER = "NEEDS_TEACHER"
