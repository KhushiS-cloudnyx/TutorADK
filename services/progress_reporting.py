"""Deterministic reports calculated exclusively from persisted learning data."""

from typing import Any

from config.learning_config import MasteryStatus
from services.persistence_service import PersistenceService

_VALID_SCORE_RANGE = (0, 100)
_UNRESOLVED_ESCALATION_STATUSES = {"OPEN", "IN_PROGRESS"}


class ProgressReportingService:
    def __init__(self, persistence: PersistenceService | None = None):
        self.persistence = persistence or PersistenceService()

    def get_student_report(self, student_id: str) -> dict[str, Any]:
        records = self._student_records(student_id)
        topics = self._topic_summaries(records)
        progress = records["progress"][0] if records["progress"] else None
        current_topic = progress["current_topic"] if progress else None
        plan = self._latest_plan(records["plans"], current_topic)
        topic_assessments = [
            item
            for item in records["assessments"]
            if item["topic"] == current_topic
        ]
        trends = self._assessment_trends(topic_assessments)
        recent = list(reversed(trends[-5:]))
        recommendation = self._recommendation(progress, plan, records)
        return {
            **records["student"],
            "student_name": records["student"]["name"],
            "current_topic": current_topic,
            "diagnostic_score": progress["diagnostic_score"] if progress else None,
            "target_mastery": progress["target_mastery"] if progress else None,
            "current_mastery": progress["current_mastery"] if progress else None,
            "attempts": progress["attempts"] if progress else 0,
            "mastery_status": progress["mastery_status"] if progress else None,
            "pacing_status": progress["pacing_status"] if progress else None,
            "current_teaching_strategy": (
                progress["current_teaching_strategy"] if progress else None
            ),
            "knowledge_gaps": plan["knowledge_gaps"] if plan else [],
            "planned_learning_steps": plan["learning_steps"] if plan else [],
            "learning_plan_status": plan["plan_status"] if plan else None,
            "recent_assessment_history": recent,
            "topics": topics,
            "learning_recommendation": recommendation["message"],
            "next_action": recommendation["next_action"],
            "allowed_to_advance": recommendation["allowed_to_advance"],
            "teacher_review_pending": recommendation["teacher_review_pending"],
        }

    def get_topic_progress(self, student_id: str) -> dict[str, Any]:
        records = self._student_records(student_id)
        return {
            "student_id": student_id,
            "topics": self._topic_summaries(records),
        }

    def get_assessment_trends(
        self, student_id: str, topic: str | None = None
    ) -> dict[str, Any]:
        records = self._student_records(student_id)
        assessments = records["assessments"]
        if topic:
            assessments = [item for item in assessments if item["topic"] == topic]
        return {
            "student_id": student_id,
            "topic": topic,
            "assessments": self._assessment_trends(assessments),
        }

    def get_teacher_student_report(self, student_id: str) -> dict[str, Any]:
        records = self._student_records(student_id)
        topics = self._topic_summaries(records)
        progress = records["progress"][0] if records["progress"] else None
        current_topic = progress["current_topic"] if progress else None
        current_plan = self._latest_plan(records["plans"], current_topic)
        trends = self._assessment_trends(records["assessments"])
        latest_assessment = trends[-1] if trends else None
        strategies = list(
            dict.fromkeys(item["teaching_strategy"] for item in trends)
        )
        unresolved = [
            item
            for item in records["escalations"]
            if item["escalation_status"] in _UNRESOLVED_ESCALATION_STATUSES
        ]
        escalations = self._enrich_escalations(records)
        intervention_required = bool(unresolved) or bool(
            progress and progress["mastery_status"] == MasteryStatus.NEEDS_TEACHER
        )
        return {
            **records["student"],
            "student_name": records["student"]["name"],
            "current_topic": current_topic,
            "diagnostic_score": progress["diagnostic_score"] if progress else None,
            "current_mastery": progress["current_mastery"] if progress else None,
            "target_mastery": progress["target_mastery"] if progress else None,
            "total_assessment_attempts": sum(
                item["attempts"] for item in records["progress"]
            ),
            "latest_assessment_score": (
                latest_assessment["score_percentage"] if latest_assessment else None
            ),
            "learning_plan_status": (
                current_plan["plan_status"] if current_plan else None
            ),
            "knowledge_gaps": current_plan["knowledge_gaps"] if current_plan else [],
            "previous_teaching_strategies": strategies,
            "performance_across_attempts": trends,
            "topics_completed": [
                topic for topic in topics if topic["mastery_status"] == "MASTERED"
            ],
            "topics_requiring_support": [
                topic
                for topic in topics
                if topic["mastery_status"]
                in {"IN_REMEDIATION", "NEEDS_TEACHER"}
                or topic["pacing_status"] in {"BEHIND_SCHEDULE", "STUCK"}
            ],
            "current_status": progress["mastery_status"] if progress else None,
            "pacing_status": progress["pacing_status"] if progress else None,
            "struggling": bool(
                progress
                and (
                    progress["mastery_status"] == "IN_REMEDIATION"
                    or progress["pacing_status"] in {"BEHIND_SCHEDULE", "STUCK"}
                )
            ),
            "teacher_intervention_required": intervention_required,
            "intervention_reason": (
                unresolved[0]["reason"]
                if unresolved
                else (
                    progress["next_action"]
                    if progress
                    and progress["mastery_status"] == MasteryStatus.NEEDS_TEACHER
                    else None
                )
            ),
            "recommended_teacher_action": (
                "Review the persisted assessment history and record an intervention."
                if intervention_required
                else "Continue monitoring progress against the active learning plan."
            ),
            "escalations": escalations,
            "topics": topics,
        }

    def get_class_progress(
        self, course: str, grade: str | None = None
    ) -> dict[str, Any]:
        student_records = self.persistence.get_course_learning_records(course, grade)
        summaries: list[dict[str, Any]] = []
        latest_progress_records: list[dict[str, Any]] = []
        unresolved_escalations: list[dict[str, Any]] = []

        for records in student_records:
            student_topics = self._topic_summaries(records)
            progress = records["progress"][0] if records["progress"] else None
            if progress:
                latest_progress_records.append(progress)
            progress_by_topic = {
                item["current_topic"]: item for item in records["progress"]
            }
            for escalation in records["escalations"]:
                if (
                    escalation["escalation_status"]
                    not in _UNRESOLVED_ESCALATION_STATUSES
                ):
                    continue
                item = dict(escalation)
                topic_progress = progress_by_topic.get(item["topic"])
                if topic_progress:
                    item["target_mastery"] = (
                        item.get("target_mastery")
                        if item.get("target_mastery") is not None
                        else topic_progress["target_mastery"]
                    )
                    item["current_mastery"] = (
                        item.get("current_mastery")
                        if item.get("current_mastery") is not None
                        else topic_progress["current_mastery"]
                    )
                unresolved_escalations.append(item)
            summaries.append(
                {
                    "student_id": records["student"]["student_id"],
                    "student_name": records["student"]["name"],
                    "course": records["student"]["course"],
                    "grade": records["student"]["grade"],
                    "topic": progress["current_topic"] if progress else None,
                    "mastery": progress["current_mastery"] if progress else None,
                    "target_mastery": progress["target_mastery"] if progress else None,
                    "attempts": progress["attempts"] if progress else 0,
                    "mastery_status": progress["mastery_status"] if progress else None,
                    "pacing_status": progress["pacing_status"] if progress else None,
                    "intervention_required": bool(
                        any(item["student_id"] == records["student"]["student_id"]
                            for item in unresolved_escalations)
                        or (
                            progress
                            and progress["mastery_status"]
                            == MasteryStatus.NEEDS_TEACHER
                        )
                    ),
                }
            )

        valid_mastery = [
            float(item["current_mastery"])
            for item in latest_progress_records
            if self._valid_score(item.get("current_mastery"))
        ]
        return {
            "course": course,
            "grade": grade,
            "total_students": len(student_records),
            "students_on_schedule": sum(
                item["pacing_status"] == "ON_SCHEDULE" for item in summaries
            ),
            "students_behind_schedule": sum(
                item["pacing_status"] in {"BEHIND_SCHEDULE", "STUCK"}
                for item in summaries
            ),
            "students_in_remediation": sum(
                item["mastery_status"] == "IN_REMEDIATION" for item in summaries
            ),
            "students_mastered": sum(
                item["mastery_status"] == "MASTERED" for item in summaries
            ),
            "students_requiring_intervention": sum(
                item["intervention_required"] for item in summaries
            ),
            "average_mastery": (
                round(sum(valid_mastery) / len(valid_mastery), 1)
                if valid_mastery
                else None
            ),
            "students": summaries,
            "unresolved_escalations": unresolved_escalations,
        }

    def _student_records(self, student_id: str) -> dict[str, Any]:
        records = self.persistence.get_student_learning_records(student_id)
        if records is None:
            raise ValueError("Student record was not found.")
        return records

    @staticmethod
    def _latest_plan(
        plans: list[dict[str, Any]], topic: str | None
    ) -> dict[str, Any] | None:
        return next((plan for plan in plans if plan["topic"] == topic), None)

    def _topic_summaries(self, records: dict[str, Any]) -> list[dict[str, Any]]:
        plans: dict[str, dict[str, Any]] = {}
        for plan in records["plans"]:
            plans.setdefault(plan["topic"], plan)
        progress_topics = {
            progress["current_topic"]: progress for progress in records["progress"]
        }
        summaries = [
            {
                "topic": progress["current_topic"],
                "current_mastery": progress["current_mastery"],
                "target_mastery": progress["target_mastery"],
                "diagnostic_score": progress["diagnostic_score"],
                "attempts": progress["attempts"],
                "mastery_status": (
                    "NOT_STARTED"
                    if progress["attempts"] == 0
                    and progress["current_mastery"] == 0
                    and progress["mastery_status"] == "IN_PROGRESS"
                    else progress["mastery_status"]
                ),
                "pacing_status": progress["pacing_status"],
                "current_teaching_strategy": progress["current_teaching_strategy"],
                "knowledge_gaps": plans.get(
                    progress["current_topic"], {}
                ).get("knowledge_gaps", []),
                "learning_plan_status": plans.get(
                    progress["current_topic"], {}
                ).get("plan_status"),
                "last_updated": progress["last_updated"],
            }
            for progress in records["progress"]
        ]
        for topic, plan in plans.items():
            if topic in progress_topics:
                continue
            summaries.append(
                {
                    "topic": topic,
                    "current_mastery": 0,
                    "target_mastery": plan["target_mastery"],
                    "diagnostic_score": None,
                    "attempts": 0,
                    "mastery_status": "NOT_STARTED",
                    "pacing_status": None,
                    "current_teaching_strategy": None,
                    "knowledge_gaps": plan["knowledge_gaps"],
                    "learning_plan_status": plan["plan_status"],
                    "last_updated": plan["updated_at"],
                }
            )
        return summaries

    @staticmethod
    def _assessment_trends(
        assessments: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        ordered = sorted(
            assessments,
            key=lambda item: (
                item["created_at"],
                item["topic"],
                item["attempt_number"],
            ),
        )
        previous_by_topic: dict[str, float] = {}
        trends = []
        for assessment in ordered:
            topic = assessment["topic"]
            score = float(assessment["score_percentage"])
            previous = previous_by_topic.get(topic)
            change = round(score - previous, 1) if previous is not None else None
            trends.append(
                {
                    "assessment_id": assessment["assessment_id"],
                    "topic": topic,
                    "attempt_number": assessment["attempt_number"],
                    "created_at": assessment["created_at"],
                    "score_percentage": score,
                    "previous_score": previous,
                    "score_change": change,
                    "performance_change": (
                        "first_attempt"
                        if change is None
                        else "improved"
                        if change > 0
                        else "declined"
                        if change < 0
                        else "unchanged"
                    ),
                    "identified_weaknesses": assessment["identified_weaknesses"],
                    "feedback": assessment["feedback"],
                    "teaching_strategy": assessment["teaching_strategy"],
                }
            )
            previous_by_topic[topic] = score
        return trends

    @staticmethod
    def _recommendation(
        progress: dict[str, Any] | None,
        plan: dict[str, Any] | None,
        records: dict[str, Any],
    ) -> dict[str, Any]:
        if progress is None:
            return {
                "message": "No topic progress is stored yet.",
                "next_action": None,
                "allowed_to_advance": False,
                "teacher_review_pending": False,
            }
        open_escalation = any(
            item["topic"] == progress["current_topic"]
            and item["escalation_status"] in _UNRESOLVED_ESCALATION_STATUSES
            for item in records["escalations"]
        )
        status = progress["mastery_status"]
        mastered = (
            status == MasteryStatus.MASTERED
            and progress["current_mastery"] >= progress["target_mastery"]
        )
        if open_escalation or status == MasteryStatus.NEEDS_TEACHER:
            return {
                "message": "Pause this topic for teacher review; do not advance.",
                "next_action": progress["next_action"],
                "allowed_to_advance": False,
                "teacher_review_pending": True,
            }
        if mastered:
            return {
                "message": (
                    "Mastery target is achieved. Continue only to the next topic "
                    "already approved in the learning plan."
                ),
                "next_action": progress["next_action"],
                "allowed_to_advance": True,
                "teacher_review_pending": False,
            }
        gaps = plan["knowledge_gaps"] if plan else []
        gap_text = ", ".join(gaps) if gaps else "the current learning objective"
        return {
            "message": f"Continue practicing {gap_text}; the mastery target is not yet met.",
            "next_action": progress["next_action"],
            "allowed_to_advance": False,
            "teacher_review_pending": False,
        }

    @staticmethod
    def _enrich_escalations(records: dict[str, Any]) -> list[dict[str, Any]]:
        progress_by_topic = {
            item["current_topic"]: item for item in records["progress"]
        }
        escalations = []
        for escalation in records["escalations"]:
            data = dict(escalation)
            progress = progress_by_topic.get(escalation["topic"])
            if progress:
                data["target_mastery"] = (
                    escalation.get("target_mastery")
                    if escalation.get("target_mastery") is not None
                    else progress["target_mastery"]
                )
                data["current_mastery"] = (
                    escalation.get("current_mastery")
                    if escalation.get("current_mastery") is not None
                    else progress["current_mastery"]
                )
            escalations.append(data)
        return escalations

    @staticmethod
    def _valid_score(value: Any) -> bool:
        return (
            isinstance(value, (int, float))
            and _VALID_SCORE_RANGE[0] <= value <= _VALID_SCORE_RANGE[1]
        )
