"""
Unit tests for backend/command_parser.py and backend/storage.py.
Verifies deterministic Zero-LLM parsing of dates, times, categories, priorities,
secondary intents, shutdown commands, and atomic JSON storage.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pytest

from backend.command_parser import parse_command
from backend.storage import PlannerStorage


# Fixed reference clock: Wednesday, 2026-06-10 14:00:00
REF_NOW = datetime(2026, 6, 10, 14, 0, 0)


def test_doctor_appointment_next_week_monday_at_1530():
    # 2026-06-10 is Wednesday -> next week Monday is 2026-06-15
    cmd = parse_command("add a doctor's appointment next week monday at 15:30", now=REF_NOW)
    assert cmd.intent == "ADD_ENTRY"
    assert cmd.entry is not None
    assert cmd.entry["date"] == "2026-06-15"
    assert cmd.entry["time"] == "15:30"
    assert cmd.entry["title"] == "Doctor's appointment"
    assert cmd.entry["category"] == "Clinical"
    assert cmd.entry["priority"] == "Priority"
    assert cmd.entry["completed"] is False


def test_doctor_appointment_next_week_on_thursday_at_12():
    # Sunday 2026-12-20 -> next week Thursday is 2026-12-24
    sunday = datetime(2026, 12, 20, 19, 24, 0)
    cmd = parse_command(
        "Add a doctor's appointment next week on thursday at 12", now=sunday
    )
    assert cmd.intent == "ADD_ENTRY"
    assert cmd.entry is not None
    assert cmd.entry["date"] == "2026-12-24"
    assert cmd.entry["time"] == "12:00"
    assert cmd.entry["title"] == "Doctor's appointment"
    assert cmd.entry["category"] == "Clinical"


def test_schedule_thesis_review_tomorrow_at_9_am():
    # Tomorrow from 2026-06-10 is 2026-06-11
    cmd = parse_command("schedule thesis review tomorrow at 9 am", now=REF_NOW)
    assert cmd.intent == "ADD_ENTRY"
    assert cmd.entry is not None
    assert cmd.entry["date"] == "2026-06-11"
    assert cmd.entry["time"] == "09:00"
    assert cmd.entry["title"] == "Thesis review"
    assert cmd.entry["category"] == "Research"


def test_remind_me_pay_rent_on_the_1st():
    # Reference is 2026-06-10 -> upcoming 1st is 2026-07-01
    cmd = parse_command("remind me to pay rent on the 1st", now=REF_NOW)
    assert cmd.intent == "ADD_ENTRY"
    assert cmd.entry is not None
    assert cmd.entry["date"] == "2026-07-01"
    assert cmd.entry["time"] == ""
    assert cmd.entry["title"] == "Pay rent"
    assert cmd.entry["category"] == "Personal"


def test_urgent_deadline_submission_no_colon_whisper_time():
    # 2026-06-10 is Wednesday -> upcoming Friday is 2026-06-12
    cmd = parse_command("add urgent deadline submission friday at 17 00", now=REF_NOW)
    assert cmd.intent == "ADD_ENTRY"
    assert cmd.entry is not None
    assert cmd.entry["date"] == "2026-06-12"
    assert cmd.entry["time"] == "17:00"
    assert cmd.entry["priority"] == "Critical"
    assert cmd.entry["category"] == "Work"
    assert "submission" in cmd.entry["title"].lower()


def test_four_digit_military_time_without_colon():
    cmd = parse_command("book dentist checkup tomorrow at 1530", now=REF_NOW)
    assert cmd.intent == "ADD_ENTRY"
    assert cmd.entry is not None
    assert cmd.entry["date"] == "2026-06-11"
    assert cmd.entry["time"] == "15:30"
    assert cmd.entry["category"] == "Clinical"


def test_spoken_clock_expressions():
    cmd = parse_command("schedule client standup tomorrow at half past 3 pm", now=REF_NOW)
    assert cmd.intent == "ADD_ENTRY"
    assert cmd.entry is not None
    assert cmd.entry["time"] == "15:30"
    assert cmd.entry["category"] == "Work"

    cmd_noon = parse_command("add lunch with team tomorrow at noon", now=REF_NOW)
    assert cmd_noon.intent == "ADD_ENTRY"
    assert cmd_noon.entry is not None
    assert cmd_noon.entry["time"] == "12:00"


def test_add_without_date_defaults_to_today():
    cmd = parse_command("add buy groceries", now=REF_NOW)
    assert cmd.intent == "ADD_ENTRY"
    assert cmd.entry is not None
    assert cmd.entry["date"] == "2026-06-10"
    assert cmd.entry["time"] == ""
    assert cmd.entry["title"] == "Buy groceries"


@pytest.mark.parametrize(
    "phrase",
    [
        "shut down",
        "Shut down.",
        "shutdown",
        "dismiss",
        "Deactivate!",
        "goodbye",
        "that's all",
        "go to sleep",
    ],
)
def test_shutdown_intents(phrase: str):
    cmd = parse_command(phrase, now=REF_NOW)
    assert cmd.intent == "SHUT_DOWN"


@pytest.mark.parametrize("noise", ["", "   ", "...", "a", "123", "?!?"])
def test_empty_and_noise(noise: str):
    cmd = parse_command(noise, now=REF_NOW)
    assert cmd.intent == "EMPTY"


def test_complete_and_delete_intents():
    c = parse_command("complete doctor's appointment", now=REF_NOW)
    assert c.intent == "COMPLETE_ENTRY"
    assert c.query == "Doctor's appointment"

    d = parse_command("delete thesis review", now=REF_NOW)
    assert d.intent == "DELETE_ENTRY"
    assert d.query == "Thesis review"


def test_unknown_chatter():
    cmd = parse_command("hello there how is the weather", now=REF_NOW)
    assert cmd.intent == "UNKNOWN"


def test_storage_atomic_persistence_and_matching(tmp_path: Path):
    data_file = tmp_path / "planner_data.json"
    storage = PlannerStorage(data_file=data_file)

    assert storage.load_entries() == []
    saved = storage.add_entry(
        {
            "title": "Doctor's appointment",
            "date": "2026-06-15",
            "time": "15:30",
            "category": "Clinical",
            "priority": "Priority",
        }
    )
    assert saved["id"].startswith("rk_")
    assert data_file.exists()

    # Second write creates rolling backup
    storage.add_entry(
        {
            "title": "Thesis review",
            "date": "2026-06-11",
            "time": "09:00",
            "category": "Research",
            "priority": "Standard",
        }
    )
    assert (tmp_path / "planner_data.bak.json").exists()
    assert len(storage.load_entries()) == 2

    # Complete and delete
    completed = storage.complete_entry("doctor's appointment")
    assert completed is not None
    assert completed["completed"] is True

    deleted = storage.delete_entry("thesis review")
    assert deleted is not None
    assert len(storage.load_entries()) == 1
