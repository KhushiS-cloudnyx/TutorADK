"""SQLAlchemy engine, session lifecycle, and schema initialization."""

from contextlib import contextmanager
import os
from pathlib import Path
from typing import Iterator

from dotenv import load_dotenv
from sqlalchemy import Engine, create_engine, event, inspect, select, text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

PROJECT_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(PROJECT_ROOT / ".env", override=False)


class Base(DeclarativeBase):
    pass


def default_database_url() -> str:
    database_path = PROJECT_ROOT / "database" / "learning_tutor.db"
    database_path.parent.mkdir(parents=True, exist_ok=True)
    return URL.create("sqlite", database=str(database_path)).render_as_string(
        hide_password=False
    )


def make_engine(database_url: str | URL | None = None) -> Engine:
    resolved_url = make_url(database_url or default_database_url())
    connect_args = (
        {"check_same_thread": False}
        if resolved_url.get_backend_name() == "sqlite"
        else {}
    )
    engine = create_engine(
        resolved_url,
        connect_args=connect_args,
        pool_pre_ping=True,
    )
    if resolved_url.get_backend_name() == "sqlite":
        @event.listens_for(engine, "connect")
        def enable_foreign_keys(dbapi_connection, _connection_record) -> None:
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()
    return engine


DATABASE_URL = os.environ.get("DATABASE_URL") or default_database_url()
engine = make_engine(DATABASE_URL)
SessionLocal = sessionmaker(bind=engine, class_=Session, expire_on_commit=False)


@contextmanager
def session_scope(
    factory: sessionmaker[Session] = SessionLocal,
) -> Iterator[Session]:
    """Provide one transaction per use case, always committing or rolling back."""
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def initialize_database(target_engine: Engine = engine) -> None:
    """Create tables and apply compatible additions to existing schemas."""
    from database import models  # noqa: F401
    from database.models import (
        AssessmentHistory,
        StudentProgress,
        TeacherEscalation,
    )

    Base.metadata.create_all(target_engine)
    escalation_table = TeacherEscalation.__table__
    additions = {
        "previous_scores": "JSON NOT NULL DEFAULT '[]'",
        "target_mastery": "INTEGER",
        "current_mastery": "FLOAT",
        "teacher_notes": "TEXT NOT NULL DEFAULT ''",
        "resolution_notes": "TEXT",
    }
    with target_engine.begin() as connection:
        existing = {
            column["name"] for column in inspect(connection).get_columns(
                escalation_table.name
            )
        }
        missing = [name for name in additions if name not in existing]
        for name in missing:
            connection.execute(
                text(
                    f'ALTER TABLE "{escalation_table.name}" '
                    f'ADD COLUMN "{name}" {additions[name]}'
                )
            )
        if missing:
            connection.execute(
                text("DROP INDEX IF EXISTS uq_escalation_open_student_topic")
            )
            index = next(
                item
                for item in escalation_table.indexes
                if item.name == "uq_escalation_unresolved_student_topic"
            )
            index.drop(connection, checkfirst=True)
            index.create(connection, checkfirst=True)
    if missing:
        with Session(target_engine) as session:
            escalations = session.scalars(select(TeacherEscalation)).all()
            for escalation in escalations:
                progress = session.scalar(
                    select(StudentProgress).where(
                        StudentProgress.student_id == escalation.student_id,
                        StudentProgress.current_topic == escalation.topic,
                    )
                )
                if progress is not None:
                    escalation.target_mastery = (
                        escalation.target_mastery or progress.target_mastery
                    )
                    escalation.current_mastery = (
                        escalation.current_mastery
                        if escalation.current_mastery is not None
                        else progress.current_mastery
                    )
                if not escalation.previous_scores:
                    escalation.previous_scores = list(
                        session.scalars(
                            select(AssessmentHistory.score_percentage)
                            .where(
                                AssessmentHistory.student_id
                                == escalation.student_id,
                                AssessmentHistory.topic == escalation.topic,
                                AssessmentHistory.attempt_number
                                < escalation.total_attempts,
                            )
                            .order_by(AssessmentHistory.attempt_number)
                        )
                    )
            session.commit()


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(description="Initialize the learning database.")
    parser.add_argument("command", choices=["init"], help="Database command.")
    parser.parse_args()
    initialize_database()
    print("Learning database initialized.")


if __name__ == "__main__":
    main()
