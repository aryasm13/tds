"""Synthetic checks for attendance.py. Run: uv run --with pytest --with openpyxl pytest PROJECT2 -q"""
import importlib.util
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

SCRIPT = Path(__file__).with_name("attendance.py")
spec = importlib.util.spec_from_file_location("attendance", SCRIPT)
att = importlib.util.module_from_spec(spec)
spec.loader.exec_module(att)


def run(*args):
    out = subprocess.run([sys.executable, str(SCRIPT), *map(str, args), "--domains", "example.edu"],
                         capture_output=True, text=True, check=True)
    return out.stdout.split(), out.stderr


def write(folder, name, text):
    (folder / name).write_text(text.strip() + "\n", encoding="utf-8")


@pytest.mark.parametrize("value, unit, expected", [
    ("1 hr 2 min", None, 62), ("52 min", None, 52), ("0:52:10", None, 52 + 10 / 60), ("45 sec", None, 0.75),
    ("3125", "s", 3125 / 60), (7, "m", 7), ("4:30", None, 4.5), (timedelta(minutes=7), None, 7), ("", None, None),
])
def test_minutes(value, unit, expected):
    got = att.minutes(value, unit)
    assert got == pytest.approx(expected) if expected is not None else got is None


def test_time_in_caps_a_first_join_to_last_exit_span_by_the_duration():
    t = datetime(2026, 10, 14, 10, 0)
    assert att.time_in([(4, t, t + timedelta(minutes=90))]) == pytest.approx(4)


def test_time_in_does_not_double_count_two_devices():
    t = datetime(2026, 10, 14, 10, 0)
    rows = [(30, t, t + timedelta(minutes=30)), (30, t + timedelta(minutes=10), t + timedelta(minutes=40))]
    assert att.time_in(rows) == pytest.approx(40)


def test_time_in_adds_separate_visits():
    t = datetime(2026, 10, 14, 10, 0)
    rows = [(None, t, t + timedelta(minutes=3)), (None, t + timedelta(minutes=20), t + timedelta(minutes=23))]
    assert att.time_in(rows) == pytest.approx(6)


@pytest.fixture
def reports(tmp_path):
    write(tmp_path, "TDS Workshop 2026-10-14.csv", """
First name,Last name,Email,Duration,Time joined,Time exited
Alice,A,alice@example.edu,1 hr 2 min,10:00 AM,11:02 AM
Bob,B,bob@example.edu,4 min,10:00 AM,11:30 AM
Carol,C,carol@example.edu,5 min,10:00 AM,10:05 AM
Prof,P,prof@example.org,1 hr 30 min,10:00 AM,11:30 AM
""")
    write(tmp_path, "Course Ideation 2026-10-19.csv", """
Full name,Email,Joined,Left
Alice,alice@example.edu,2026-10-19 10:00:00,2026-10-19 10:03:00
Alice,alice@example.edu,2026-10-19 10:20:00,2026-10-19 10:23:00
Bob,bob@example.edu,2026-10-19 10:00:00,2026-10-19 10:04:00
Carol,carol@example.edu,2026-10-19 10:00:00,2026-10-19 10:06:00
Carol,carol@example.edu,2026-10-19 10:01:00,2026-10-19 10:05:00
""")
    write(tmp_path, "TDS Workshop 2026-09-30.csv", """
Email,Duration
alice@example.edu,60 min
""")
    return tmp_path


def test_answer_counts_five_minutes_and_skips_staff(reports):
    answer, _ = run(reports, "--min-sessions", 2, "--expect", 3)
    assert answer == ["alice@example.edu", "carol@example.edu"]


def test_date_window_drops_sessions_outside_it(reports):
    answer, err = run(reports, "--min-sessions", 3, "--expect", 2, "--since", "2026-10-01", "--until", "2026-12-01")
    assert answer == [] and "WARNING" not in err
    answer, _ = run(reports, "--min-sessions", 3, "--expect", 3)
    assert answer == ["alice@example.edu"]


def test_match_filters_by_title(reports):
    answer, _ = run(reports, "--min-sessions", 1, "--match", "ideation", "--expect", 1)
    assert answer == ["alice@example.edu", "carol@example.edu"]


def test_duplicate_download_is_skipped(reports):
    (reports / "copy.csv").write_bytes((reports / "TDS Workshop 2026-10-14.csv").read_bytes())
    answer, err = run(reports, "--min-sessions", 3, "--expect", 3)
    assert answer == ["alice@example.edu"] and "same content" in err


def test_combined_file_is_grouped_and_dated_per_session(tmp_path):
    write(tmp_path, "all-meetings-2026-12-02.csv", """
Date,Meeting Code,Participant Identifier,Duration
2026-09-28T10:00:00Z,aaa-bbbb-ccc,alice@example.edu,3600
2026-10-05T10:00:00Z,ddd-eeee-fff,alice@example.edu,299
2026-10-05T10:00:00Z,ddd-eeee-fff,bob@example.edu,300
2026-10-12T10:00:00Z,ggg-hhhh-iii,bob@example.edu,1200
""")
    answer, err = run(tmp_path, "--min-sessions", 2, "--since", "2026-10-01", "--expect", 2, "--report")
    assert answer == ["bob@example.edu"]
    assert "2026-10-05" in err and "2026-10-12" in err and "2026-09-28" not in err


def test_xlsx_prefers_the_join_leave_sheet(tmp_path):
    openpyxl = pytest.importorskip("openpyxl")
    wb = openpyxl.Workbook()
    wb.active.append(["Attendance report"])
    wb.active.append(["Full name", "Email", "Time in call"])
    wb.active.append(["Alice", "alice@example.edu", "10 min"])
    details = wb.create_sheet("Details")
    details.append(["Full name", "Email", "Joined", "Left"])
    details.append(["Alice", "alice@example.edu", datetime(2026, 10, 14, 10, 0), datetime(2026, 10, 14, 10, 3)])
    wb.save(tmp_path / "TDS Workshop 2026-10-14.xlsx")
    assert run(tmp_path, "--min-sessions", 1, "--expect", 1)[0] == []
    assert run(tmp_path, "--min-sessions", 1, "--min-minutes", 3, "--expect", 1)[0] == ["alice@example.edu"]
