"""Server-side role checks for teacher-only reporting operations."""

import os


def is_authorized_teacher(user_id: str | None) -> bool:
    """Check a deployment-managed teacher ID allowlist."""
    if not user_id:
        return False
    configured_ids = {
        item.strip()
        for item in os.getenv("TEACHER_USER_IDS", "").split(",")
        if item.strip()
    }
    return user_id in configured_ids


def require_teacher_access(user_id: str | None) -> str:
    if not is_authorized_teacher(user_id):
        raise PermissionError("Teacher access is not authorized for this user.")
    return user_id
