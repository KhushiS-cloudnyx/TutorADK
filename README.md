# Personalized Learning Tutor Agent

MVP 5 adds deterministic student/teacher progress reporting and a teacher
escalation review workflow. It preserves the MVP 1 Ollama foundation, MVP 2
onboarding and curriculum planning, MVP 3 adaptive tutoring and assessment,
and MVP 4 SQLAlchemy persistence and the official Model Context Protocol (MCP)
server.

## Requirements

- Python 3.10 or later
- Ollama running locally with the configured model available
- SQLAlchemy 2.x and the official MCP Python SDK (installed from requirements)

## Setup

From this directory, install dependencies and configure Ollama:

```powershell
..\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
$env:PYTHONUTF8 = "1"
```

The activation command uses the existing workspace virtual environment. For a
separate checkout, create and activate a virtual environment before installing.

Edit `.env` if your Ollama URL or model differs. The
default is `llama3.1:8b` at `http://localhost:11434`; model requests have a
configurable 600-second timeout to accommodate slower local CPU inference.

Confirm that the server and configured model are available:

```powershell
python -m services.ollama_service
```

## Run the ADK web interface

Run from this directory, which contains the discoverable root `agent.py`:

```powershell
adk web
```

The development interface is normally available at `http://localhost:8000`.

## Student onboarding and learning workflow

1. The student shares their name, course, grade or learning level, topic, and
   learning objective. The ADK user ID is used as `student_id`; target mastery
   defaults to 80 percent and can be changed.
2. The student agrees to a diagnostic. The assessment service asks Ollama to
   generate three topic-specific questions with private answer references and
   scoring rubrics. The agent presents one question at a time.
3. Each answer is evaluated by Ollama against its question, expected answer,
   and rubric. The score is calculated deterministically from the model's
   per-answer points. Missed or partially understood concepts become knowledge
   gaps; fully correct concepts are recorded as understood.
4. After the diagnostic, the Curriculum Planner Agent uses the profile and
   results to generate a Pydantic-validated learning path and saves it to the
   current ADK session.
5. Later turns reuse the session profile, diagnostic, plan, and current status.
6. After the plan is ready, the student begins adaptive learning. The Tutor
   Agent teaches the current objective, the Quiz Agent generates and presents
   topic-specific questions, and the Mastery Controller updates progress.
7. The actual ADK `LoopAgent` pauses for real student quiz answers. Below-target
   attempts apply a new teaching strategy and repeat the tutor-quiz-mastery
   cycle. Mastery or the attempt cap terminates the loop.
8. Student profile, curriculum plans, diagnostic scores, assessments, mastery,
   selected strategies, next actions, and teacher escalations are persisted in
   the configured database. A new ADK session can restore durable learning
   state with `restore_student_learning_state`.

The planner does not replace the assessment with a guessed score. Invalid model
JSON or plan data raises an error rather than being replaced with a canned
response.

## Example learning plan

For a Grade 10 Biology student studying photosynthesis who demonstrates light
absorption but needs help with carbon fixation, a plan may include:

- **Diagnostic:** 50%; understood: light absorption; gap: carbon fixation.
- **Strategy:** use a labeled chloroplast diagram and short worked examples.
- **Steps:** review the Calvin cycle; trace how carbon dioxide becomes sugar;
  connect the light reactions to glucose production.
- **Next action:** explain the Calvin cycle in your own words.

The exact questions, score, strategies, and steps are generated from the
student's answers and profile; this example is illustrative.

## Adaptive tutoring and mastery loop

The application uses centralized defaults of 80% target mastery and a maximum
of 4 attempts. They can be configured with `TARGET_MASTERY` and
`MAX_LEARNING_ATTEMPTS`.

Teaching strategies are selected deterministically:

- first unsuccessful attempt: `WORKED_EXAMPLE`
- second unsuccessful attempt: `VISUAL_EXPLANATION`
- third unsuccessful attempt: `SIMPLER_ANALOGY`
- attempt cap: `NEEDS_TEACHER`

A score at or above target mastery produces `MASTERED`. A below-target score
with attempts remaining produces `IN_REMEDIATION`. The attempt cap produces
`NEEDS_TEACHER`. The loop never advances to a new topic before mastery.

Multiple-choice answers are scored locally against the private answer key.
Short answers use the configured Ollama model with the private expected answer
and rubric. Assessment IDs, attempt counts, and completed assessments are kept
in ADK session state and the database so duplicate submissions are not counted
twice.

## Database architecture

The database implementation is in `database/`:

- `database.py` creates the SQLAlchemy engine and session factory, enables
  SQLite foreign keys, and provides commit/rollback/close transaction scopes.
- `models.py` defines the declarative ORM schema.
- `repositories.py` contains query and write operations; agents do not issue
  SQL directly.
- `seed_data.py` inserts four synthetic demo students idempotently.
- `services/persistence_service.py` groups repository work into use cases and
  atomically saves assessment history, progress, and teacher escalation.

Tables and relationships:

- `students`: student ID, name, course, grade, timestamps.
- `student_progress`: one current record per student/topic; diagnostic score,
  mastery, attempts, pacing, strategy, and next action.
- `learning_plans`: JSON objectives, knowledge gaps, and learning steps.
  Earlier plans are marked `SUPERSEDED`, not deleted.
- `assessment_history`: append-only attempts with JSON questions and answers.
  A unique student/topic/attempt constraint prevents duplicate attempts.
- `teacher_escalations`: escalation history, including score/mastery snapshots,
  teacher intervention notes, resolution notes, and timestamps. A partial
  unique index prevents duplicate unresolved (`OPEN` or `IN_PROGRESS`)
  escalations for one student/topic; resolved history is retained.

Foreign keys use `RESTRICT` to protect history, score and status fields have
database constraints, and structured fields use SQLAlchemy's portable JSON
type. The same models/repositories work with SQLite or PostgreSQL.

### Database configuration and commands

`DATABASE_URL` selects the database. SQLite is the default:

```text
sqlite:///./database/learning_tutor.db
```

Run commands from the `personalized_learning_agent` directory:

```powershell
python -m database.database init
python -m database.seed_data
```

To use PostgreSQL, configure a SQLAlchemy URL such as
`postgresql+psycopg://user:password@localhost/learning_tutor` in the environment
or `.env`. The `psycopg` driver is included in `requirements.txt`; keep
credentials out of source control.

### Learning MCP server

`learning_mcp_server/server.py` uses the official
`mcp.server.fastmcp.FastMCP` server and the stdio transport. The supported ADK
`McpToolset` starts and manages the Python server subprocess; no separate MCP
daemon is needed when running ADK Web. The server initializes its configured
database when it starts.

Fourteen registered tools:

1. `get_student_profile` — basic profile and current topic.
2. `get_student_progress` — current/target mastery, attempts, status, strategy,
   pacing, and next action.
3. `update_student_mastery` — validated mastery/status update.
4. `save_assessment_result` — append an assessment attempt without exposing
   private answer keys.
5. `get_learning_plan` — latest plan for a student/topic.
6. `update_learning_plan` — update explicitly supplied plan fields.
7. `get_student_history` — redacted previous attempts and feedback.
8. `create_teacher_escalation` — create or reuse an open escalation.
9. `get_teacher_escalations` — query escalation history by student/status.
10. `get_topic_wise_progress` — list persisted progress and plans by topic.
11. `get_class_progress` — authorized course/grade statistics and unresolved
    escalations.
12. `update_teacher_escalation` — authorized teacher notes and validated
    escalation transitions.
13. `get_assessment_trends` — chronological scores and score changes.
14. `get_teacher_student_report` — authorized individual teacher report.

MCP tools use the persistence service and repositories, validate their inputs,
return structured JSON, report safe database errors, and omit answer keys from
tool responses. ADK toolsets are scoped by responsibility: the planner and
tutor receive read tools; quiz receives progress/history reads; the mastery
controller receives progress/history/escalation reads; root receives profile,
progress, plan, and escalation reads. Deterministic writes are committed
atomically by the persistence service so that an LLM cannot override mastery
or duplicate attempt transitions.

## Tests

Run isolated tests:

```powershell
python -m pytest
```

To include the real Ollama/ADK invocation test, set
`RUN_OLLAMA_INTEGRATION_TESTS=1` before running pytest. This test contacts the
configured local Ollama server and requires the model in `.env`. Unit tests
mock model responses; the opt-in tests exercise the real root-agent
conversation and the full question-generation, answer-evaluation, diagnostic
scoring, and curriculum-planning path. These live calls can be slow on CPU;
routine tests use mocked responses and remain deterministic.
The focused MVP 3 smoke test separately exercises one live tutor explanation
and one live quiz-question generation. It does not fabricate answers or count
live responses toward mastery.

MVP 4 database, MCP, ADK integration, and persistence tests use temporary
SQLite databases. The ADK/MCP integration test launches the real stdio MCP
server and verifies ADK tool discovery and invocation without calling Ollama.
The opt-in live Ollama tests remain slow and are not needed for the database
suite.

MVP 5 reporting, teacher authorization/escalation transitions, migration, MCP,
ADK composition, and persistence regression tests are included in the standard
suite. Reports are deterministic and tested with temporary SQLite databases;
the teacher identity allowlist is not a substitute for production
authentication. Live Ollama tests remain opt-in.

## MCP and ADK execution

The MCP server may be started directly by a compatible MCP host using the
stdio command below. It is not intended to be launched as an interactive
terminal application:

```powershell
python -m learning_mcp_server.server
```

ADK Web automatically starts the MCP subprocess through its `McpToolset`
connections:

```powershell
adk web
```

No separate custom frontend or MCP transport wrapper is used.

## MVP 5: progress reports and teacher escalation

The student-facing `progress_reporting_agent` is a sub-agent of the root
`agent.py`. It can retrieve the signed-in student's own persisted
summary, topic-wise progress, and assessment trends. Reports include stored
profile/course, current topic, diagnostic and mastery scores, target mastery,
attempt count, status, pace, strategy, plan gaps/status, recent assessments,
persisted planned learning steps, and the next action. Plan-only topics with no
attempts are reported as `NOT_STARTED`. Score changes and class statistics are
calculated from stored records; the agent must not invent missing values or
suggest activities absent from the saved plan. Recommendations never advance a
student before the mastery target is met, and an unresolved escalation blocks
advancement.

A separate `teacher_reporting_agent` ADK app provides:

- Individual reports with performance by attempt, topic completion, topics
  needing support, strategies tried, learning-plan status, and intervention
  status.
- Course/grade summaries with student counts, average mastery, pacing,
  remediation, mastery, and unresolved escalation counts.
- Filtered escalation history and persisted teacher notes/status transitions.

Escalations move from `OPEN` to `IN_PROGRESS` to `RESOLVED`. A teacher must
record notes before starting review and non-empty resolution notes before
resolving. Resolved records are immutable. An escalation is a persisted pending
review record; there is no email, messaging, or notification integration.
Teacher-facing reports and MCP tools enforce the configured `TEACHER_USER_IDS`
allowlist. Set it to a comma-separated list of expected ADK user IDs:

```text
TEACHER_USER_IDS=teacher-1,teacher-2
```

This allowlist is an application-level gate, not authentication. In particular,
ADK Web's user ID is client-supplied; do not treat it as verified identity or
expose the development web interface as a production teacher portal. Production
deployment must put trusted authentication and authorization in front of ADK.

Both ADK applications are discoverable from the project directory using the
standard interface:

```powershell
adk web
```

The app selector should list `learning_tutor_agent` and
`teacher_reporting_agent`. Teacher reporting uses the same configured database
and does not introduce a separate frontend or database schema.

## Troubleshooting

- The Ollama check reports a connection error if the local service is stopped
  or `OLLAMA_API_BASE` is incorrect.
- It reports the available models if `OLLAMA_MODEL` is not present.
- ADK/LiteLLM invocation errors are allowed to surface instead of being
  replaced with fabricated tutor responses.
