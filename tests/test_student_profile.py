import pytest
from pydantic import ValidationError

from models.student_profile import StudentProfile


def valid_profile_data():
    return {
        "student_id": "student-123",
        "student_name": "Maya Chen",
        "course_name": "Biology",
        "grade": "Grade 10",
        "current_topic": "Photosynthesis",
        "learning_objective": "Explain how plants convert light into chemical energy.",
    }


def test_student_profile_defaults_mastery_and_trims_fields():
    data = valid_profile_data()
    data["student_name"] = "  Maya Chen  "

    profile = StudentProfile.model_validate(data)

    assert profile.student_name == "Maya Chen"
    assert profile.target_mastery == 80


@pytest.mark.parametrize("target_mastery", [0, 101])
def test_student_profile_rejects_out_of_range_mastery(target_mastery):
    with pytest.raises(ValidationError):
        StudentProfile.model_validate(
            {**valid_profile_data(), "target_mastery": target_mastery}
        )


def test_student_profile_rejects_blank_required_fields():
    with pytest.raises(ValidationError):
        StudentProfile.model_validate(
            {**valid_profile_data(), "current_topic": "   "}
        )
