from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Optional

from core.constants import AppCategory
from utils.time_format import format_duration


@dataclass
class AppSession:
    process_name: str
    window_title: str
    start_time: datetime
    end_time: Optional[datetime]
    duration_s: float
    category: AppCategory
    is_idle: bool
    exe_path: str = ""
    was_closed: bool = False
    id: Optional[int] = field(default=None)

    @property
    def duration_formatted(self) -> str:
        return format_duration(self.duration_s)

    @property
    def is_open(self) -> bool:
        return self.end_time is None


@dataclass
class WebsiteSession:
    domain: str
    browser_process: str
    start_time: datetime
    end_time: Optional[datetime]
    duration_s: float
    was_closed: bool = False
    id: Optional[int] = field(default=None)

    @property
    def duration_formatted(self) -> str:
        return format_duration(self.duration_s)

    @property
    def is_open(self) -> bool:
        return self.end_time is None



@dataclass
class AppInfo:
    process_name: str
    display_name: str
    category: AppCategory
    icon_path: Optional[str]
    first_seen: datetime
    exe_path: str = ""
    last_seen: Optional[datetime] = None
    total_time_s: float = 0.0
    session_count: int = 0


@dataclass
class DailyStat:
    date: date
    total_screen_time_s: float
    active_time_s: float
    idle_time_s: float
    top_app: Optional[str]
    session_count: int
    unlock_count: int = 0
    category_usage_json: str = "{}"
    app_usage_json: str = "[]"
    timeline_json: str = "[]"


@dataclass
class EventLogEntry:
    timestamp: datetime
    event_type: str
    detail: str
    id: Optional[int] = field(default=None)


@dataclass
class Setting:
    key: str
    value: str


@dataclass
class FocusSchedule:
    name: str
    days_of_week: str  # comma-separated '0,1,2,3,4' (0=Monday, 6=Sunday)
    start_time: str    # 'HH:MM' (24-hour)
    end_time: str      # 'HH:MM' (24-hour)
    mode: str = "work"
    strict_mode: bool = False
    is_enabled: bool = True
    created_at: Optional[datetime] = None
    id: Optional[int] = field(default=None)

    @property
    def days_list(self) -> list[int]:
        if not self.days_of_week:
            return []
        try:
            return [int(d.strip()) for d in self.days_of_week.split(",") if d.strip()]
        except ValueError:
            return []

    def is_active_on_day(self, weekday: int) -> bool:
        return weekday in self.days_list


@dataclass
class DeepWorkSession:
    goal: str
    preset: str  # '25/5', '50/10', 'custom'
    target_work_s: float
    actual_work_s: float
    actual_break_s: float
    intervals_completed: int
    total_intervals: int
    status: str  # 'completed', 'finished_early', 'cancelled'
    started_at: datetime
    ended_at: datetime
    notes: str = ""
    id: Optional[int] = field(default=None)
    subject_id: Optional[int] = None
    study_mode: Optional[str] = None
    distractions_json: str = "[]"

    @property
    def duration_formatted(self) -> str:
        return format_duration(self.actual_work_s)


@dataclass
class StudySubject:
    name: str
    color: str = "#10B981"
    daily_target_minutes: int = 0
    weekly_target_minutes: int = 0
    is_active: bool = True
    subject_code: str = ""
    icon_name: str = "book"
    description: str = ""
    workspace_kind: str = "general"
    created_at: Optional[datetime] = None
    id: Optional[int] = field(default=None)


class DuplicateArchivedSubjectError(ValueError):
    """Raised when saving a subject whose name matches an existing archived subject."""

    def __init__(self, subject: StudySubject, message: str = "") -> None:
        self.subject = subject
        super().__init__(message or f"'{subject.name}' already exists in Archived Subjects.")


@dataclass
class StudyBlock:
    """A recurring weekly study block in the student's timetable."""

    name: str
    weekday: int
    start_time: str
    work_minutes: int
    break_minutes: int = 5
    intervals: int = 1
    subject_id: Optional[int] = None
    is_enabled: bool = True
    id: Optional[int] = field(default=None)
    completed_for_date: bool = False


@dataclass
class StudyPlannerTask:
    """An assignment, exam, or revision task with an optional reminder."""

    title: str
    task_type: str
    due_at: datetime
    subject_id: Optional[int] = None
    reminder_at: Optional[datetime] = None
    reminder_sent_at: Optional[datetime] = None
    is_completed: bool = False
    completed_at: Optional[datetime] = None
    notes: str = ""
    id: Optional[int] = field(default=None)


@dataclass
class StudyExamTopic:
    """A revision topic tracked under an exam deadline."""

    exam_task_id: int
    title: str
    status: str = "not_started"
    revision_target_minutes: int = 0
    id: Optional[int] = field(default=None)


@dataclass
class ScreenTimeBudget:
    target_type: str  # "total", "category", "app"
    target_name: str  # "Total Screen Time", "Social", "Entertainment", "chrome.exe", etc.
    daily_budget_seconds: int = 7200  # Default 2 hours
    is_enabled: bool = True
    enforce_lock: bool = False
    created_at: Optional[datetime] = None
    id: Optional[int] = field(default=None)

    @property
    def budget_formatted(self) -> str:
        h, m = divmod(self.daily_budget_seconds // 60, 60)
        if h > 0 and m > 0:
            return f"{h}h {m}m"
        elif h > 0:
            return f"{h}h"
        return f"{m}m"


@dataclass
class StudyTopic:
    """Unit or topic inside a subject workspace."""

    subject_id: int
    name: str
    unit_name: str = ""
    description: str = ""
    sort_order: int = 0
    is_completed: bool = False
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    id: Optional[int] = field(default=None)


@dataclass
class StudyNote:
    """Digital markdown note scoped to a subject and optional topic."""

    subject_id: int
    title: str
    content: str = ""
    topic_id: Optional[int] = None
    note_type: str = "markdown"
    is_pinned: bool = False
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    id: Optional[int] = field(default=None)


@dataclass
class StudyDocument:
    """Uploaded study material / PDF associated with a subject."""

    subject_id: int
    title: str
    original_filename: str
    stored_rel_path: str
    topic_id: Optional[int] = None
    original_source_path: str = ""
    page_count: int = 0
    file_size_bytes: int = 0
    last_page: int = 1
    last_zoom: float = 1.0
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    id: Optional[int] = field(default=None)


@dataclass
class StudyPdfAnnotation:
    """Persistent PDF highlight, bookmark, or page annotation."""

    document_id: int
    page_number: int
    kind: str = "highlight"  # 'highlight' | 'bookmark' | 'note'
    color: str = "#F59E0B"
    selected_text: str = ""
    note_text: str = ""
    rects_json: str = "[]"
    created_at: Optional[datetime] = None
    id: Optional[int] = field(default=None)


@dataclass
class StudyQuestion:
    """Practice or exam question tracked in a subject (optionally linked to PDF + topic)."""

    subject_id: int
    statement: str
    question_number: str = ""
    title: str = ""
    topic_id: Optional[int] = None
    document_id: Optional[int] = None
    page_number: Optional[int] = None
    status: str = "not_started"  # 'not_started' | 'practicing' | 'completed' | 'needs_revision'
    difficulty: str = "medium"   # 'easy' | 'medium' | 'hard'
    personal_notes: str = ""
    saved_solution: str = ""
    needs_revision: bool = False
    last_revised_at: Optional[datetime] = None
    revision_count: int = 0
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    id: Optional[int] = field(default=None)


@dataclass
class StudyQuestionAttachment:
    """File attachment stored against a study question."""

    question_id: int
    filename: str
    stored_rel_path: str
    mime_hint: str = ""
    created_at: Optional[datetime] = None
    id: Optional[int] = field(default=None)


CODE_ATTEMPT_OUTCOMES = (
    "untested",       # written but not run yet
    "compile_error",  # did not compile
    "runtime_error",  # crashed / segfault / infinite loop
    "wrong_output",   # ran but produced the wrong answer
    "working",        # ran and produced the expected output
)


@dataclass
class StudyCodeAttempt:
    """Saved code solution attempt linked to a question (e.g. PPS C code)."""

    question_id: int
    code_content: str
    attempt_number: int = 1
    language: str = "c"
    filename: str = "solution.c"
    notes: str = ""
    is_final_working: bool = False
    source: str = "pasted"  # 'pasted' | 'uploaded' | 'editor'
    # Debug log: how this attempt went, what broke and how it was fixed.
    outcome: str = "untested"  # see CODE_ATTEMPT_OUTCOMES
    error_text: str = ""
    fix_notes: str = ""
    created_at: Optional[datetime] = None
    id: Optional[int] = field(default=None)


@dataclass
class StudyFormula:
    """Formula entry in a subject's Formula Library."""

    subject_id: int
    name: str
    expression: str
    topic_id: Optional[int] = None
    unit_name: str = ""
    variables_desc: str = ""
    description: str = ""
    is_favourite: bool = False
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    id: Optional[int] = field(default=None)


@dataclass
class StudyRoughPage:
    """Digital Rough Notebook canvas page linked to subject / topic / question."""

    subject_id: int
    title: str = "Untitled Page"
    topic_id: Optional[int] = None
    question_id: Optional[int] = None
    page_order: int = 0
    strokes_json: str = "[]"
    background_style: str = "grid"  # 'blank' | 'grid' | 'ruled' | 'dots'
    thumbnail_rel_path: str = ""
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    id: Optional[int] = field(default=None)


@dataclass
class StudyMistake:
    """Mistake Notebook record for exam revision."""

    subject_id: int
    question_text: str
    wrong_attempt: str = ""
    correct_approach: str = ""
    student_explanation: str = ""
    topic_id: Optional[int] = None
    question_id: Optional[int] = None
    revision_status: str = "needs_revision"  # 'unreviewed' | 'needs_revision' | 'mastered'
    recorded_at: Optional[datetime] = None
    last_reviewed_at: Optional[datetime] = None
    review_count: int = 0
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    id: Optional[int] = field(default=None)


@dataclass
class CalculatorHistoryEntry:
    """Persistent scientific calculator evaluation entry."""

    expression: str
    result_text: str
    angle_mode: str = "DEG"
    is_error: bool = False
    subject_id: Optional[int] = None
    created_at: Optional[datetime] = None
    id: Optional[int] = field(default=None)


@dataclass
class LibraryCollection:
    """A user-named group of saved items (e.g. 'GSoC', 'Internships')."""

    name: str
    color: str = "#10B981"
    created_at: Optional[datetime] = None
    item_count: int = 0
    id: Optional[int] = field(default=None)


@dataclass
class LibraryItem:
    """A saved file, link or note in the personal Library."""

    title: str
    kind: str = "file"  # 'file' | 'link' | 'note'
    collection_id: Optional[int] = None
    original_filename: str = ""
    stored_rel_path: str = ""
    url: str = ""
    note: str = ""
    tags: str = ""
    extracted_text: str = ""
    file_size_bytes: int = 0
    is_pinned: bool = False
    last_opened_at: Optional[datetime] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    id: Optional[int] = field(default=None)

    @property
    def extension(self) -> str:
        name = self.original_filename or ""
        return name.rsplit(".", 1)[-1].lower() if "." in name else ""

