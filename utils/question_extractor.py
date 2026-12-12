"""Detect numbered questions in text extracted from a question-bank / lab-manual PDF.

The detector is deliberately heuristic and dependency-free. It reads page text
line by line and looks for question markers at the start of a line:

    Q1.  Q.1  Q1)  Q 1:  Q-1   Question 1:   Ques 1.   Prob 1.
    1.   1)   (1)   1 :   [1]   Program 1.   Exercise 1.   Ex 1.

A question's body runs until the next accepted marker, so sample input/output,
constraints and sub-parts (a), b), i) ...) stay attached to their question.

Plain numbers ("1.", "2)") also appear inside questions (numbered steps), so
they are only accepted while they continue the running sequence. A restart at
1 is accepted when the previous line looks like a section heading (Unit 2,
Part B, Section 3, ...). When the document uses explicit "Q" style markers,
plain numbers are ignored entirely.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Iterable, List, Optional, Sequence


@dataclass
class DetectedQuestion:
    """One question found in a document."""

    number: str               # display label, e.g. "Q4"
    text: str                 # full question text (marker removed)
    page_number: int          # 1-based page where the question starts
    ordinal: int = 0          # numeric part, used for ordering / dedup
    title: str = field(default="")

    def __post_init__(self) -> None:
        if not self.title:
            self.title = make_question_title(self.text)


# "Q1." "Q.1" "Q 1)" "Q-1:" "Question 1" "Ques. 1" "Prob 1" "Problem 1" "Program 1" "Exercise 1" "Ex 1" "Lab 1"
_EXPLICIT_RE = re.compile(
    r"""^\s*
    (?:Q(?:uestion|ues)?|Prob(?:lem)?|Program|Exercise|Ex|Lab|Task|Experiment|Exp)
    \s*[.\-#:]?\s*
    (?P<num>\d{1,3})
    \s*(?:[.):\-\]]|\s)\s*
    (?P<rest>.*)$""",
    re.IGNORECASE | re.VERBOSE,
)

# "1." "1)" "(1)" "[1]" "1 :" "1 -" (numbers only)
_PLAIN_RE = re.compile(
    r"""^\s*
    (?:\(\s*(?P<pnum>\d{1,3})\s*\)|\[\s*(?P<bnum>\d{1,3})\s*\]|(?P<num>\d{1,3})\s*[.):])
    \s+(?P<rest>\S.*)$""",
    re.VERBOSE,
)

_SECTION_RE = re.compile(
    r"^\s*(unit|part|section|module|chapter|set|week|lab\s*sheet|assignment|sheet|level)\b",
    re.IGNORECASE,
)

# Lines that are almost always page furniture, not question text.
_NOISE_RE = re.compile(r"^\s*(page\s*\d+(\s*of\s*\d+)?|\d{1,4}|-\s*\d+\s*-)\s*$", re.IGNORECASE)

_MIN_TEXT_CHARS = 8
_MAX_TITLE_CHARS = 90

_STRUCTURAL_START_RE = re.compile(
    r"^\s*(sample|input|output|example|e\.g\.|note|hint|constraints?|expected|test\s*case|explanation|marks?\b|\(?[a-hivx]{1,4}[.)]|\(?\d{1,2}[.)]|[-•*●▪])",
    re.IGNORECASE,
)


def _looks_like_heading(line: str) -> bool:
    """Short label line such as 'Multiply array elements' (no sentence punctuation)."""
    t = (line or "").strip()
    words = t.split()
    return (
        3 <= len(t) <= 60
        and 1 <= len(words) <= 8
        and not t.endswith((".", "?", "!", ":", ";", ","))
        and not _STRUCTURAL_START_RE.match(t)
    )


_BOILERPLATE_RE = re.compile(
    r"^\s*(write|develop|create|implement|design|construct|code)\s+(a|an)?\s*"
    r"((c|c\+\+|cpp|python|java|javascript|js)\s+)?"
    r"(recursive\s+|simple\s+|menu[- ]driven\s+)?"
    r"(program|function|code|algorithm|script|module|routine)(\s+in\s+\w+)?\s*"
    r"(to|that|which|for|in\s+order\s+to)?\s*[:,-]?\s*",
    re.IGNORECASE,
)


def short_title(title: str) -> str:
    """'Write a C program to reverse a number.' -> 'Reverse a number'."""
    t = (title or "").strip()
    stripped = _BOILERPLATE_RE.sub("", t, count=1).strip()
    if len(stripped) < 4 or stripped == t:
        return t
    stripped = stripped.rstrip(".")
    return stripped[:1].upper() + stripped[1:]


def make_question_title(text: str) -> str:
    """A short single-line title for list views."""
    lines = [ln.strip() for ln in (text or "").split("\n") if ln.strip()]
    if len(lines) >= 2 and _looks_like_heading(lines[0]):
        return lines[0]
    first = " ".join((text or "").split())
    # Prefer ending at the first sentence end if it is reasonably early.
    m = re.search(r"[.?!](\s|$)", first)
    if m and 20 <= m.end() <= _MAX_TITLE_CHARS:
        first = first[: m.end()].strip()
    if len(first) > _MAX_TITLE_CHARS:
        cut = first[:_MAX_TITLE_CHARS].rsplit(" ", 1)[0]
        first = (cut or first[:_MAX_TITLE_CHARS]).rstrip(",;:") + "…"
    return first


def _match_marker(line: str, explicit_only: bool) -> Optional[tuple[int, str, bool]]:
    """Return (number, rest_of_line, is_explicit) when the line starts a question."""
    m = _EXPLICIT_RE.match(line)
    if m:
        return int(m.group("num")), m.group("rest").strip(), True
    if explicit_only:
        return None
    m = _PLAIN_RE.match(line)
    if m:
        raw = m.group("num") or m.group("pnum") or m.group("bnum")
        rest = m.group("rest").strip()
        # "3.14 is pi", "2) 5 marks" style false positives: require a letter early on.
        if not re.search(r"[A-Za-z]", rest[:12]):
            return None
        return int(raw), rest, False
    return None


def _reflow(lines: List[str]) -> str:
    """Join soft-wrapped PDF lines; keep breaks before structural lines (Sample Input, a), ...)."""
    out: List[str] = []
    for raw in lines:
        line = re.sub(r"[ \t]+", " ", raw).strip()
        if not line:
            continue
        if not out:
            out.append(line)
            continue
        prev = out[-1]
        heading_break = len(out) == 1 and _looks_like_heading(prev) and line[:1].isupper()
        if heading_break or _STRUCTURAL_START_RE.match(line) or prev.endswith((":", ";")) or (
            prev.endswith((".", "?", "!")) and line[:1].isupper()
        ):
            out.append(line)
        else:
            out[-1] = f"{prev} {line}"
    return "\n".join(out).strip()


def _clean_lines(page_text: str) -> List[str]:
    lines = []
    for raw in (page_text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        line = raw.rstrip()
        if not line.strip() or _NOISE_RE.match(line):
            continue
        lines.append(line)
    return lines


def _furniture_key(line: str) -> str:
    return re.sub(r"\d+", "#", re.sub(r"\s+", " ", line.strip().lower()))


def _strip_running_headers(page_lines: List[List[str]], edge: int = 3) -> List[List[str]]:
    """Drop headers/footers/watermarks: lines repeated near the top or bottom of many pages."""
    if len(page_lines) < 2:
        return page_lines
    counts: dict[str, int] = {}
    for lines in page_lines:
        seen = set()
        for ln in lines[:edge] + lines[-edge:]:
            key = _furniture_key(ln)
            if key and key not in seen:
                seen.add(key)
                counts[key] = counts.get(key, 0) + 1
    threshold = max(2, int(round(len(page_lines) * 0.4)))
    furniture = {k for k, c in counts.items() if c >= threshold}
    # Never treat a question marker line as furniture.
    furniture = {
        k for k in furniture
        if not (_EXPLICIT_RE.match(k) or _PLAIN_RE.match(k) or _SECTION_RE.match(k))
    }
    if not furniture:
        return page_lines
    out = []
    for lines in page_lines:
        n = len(lines)
        out.append([
            ln for i, ln in enumerate(lines)
            if not ((i < edge or i >= n - edge) and _furniture_key(ln) in furniture)
        ])
    return out


def extract_questions(pages: Sequence[str]) -> List[DetectedQuestion]:
    """Detect questions across the pages of a document (``pages[i]`` = text of page i+1)."""
    page_lines = _strip_running_headers([_clean_lines(t) for t in pages])

    # Decide whether the document uses explicit "Q"-style markers.
    explicit_hits = sum(
        1 for lines in page_lines for ln in lines if _EXPLICIT_RE.match(ln)
    )
    explicit_only = explicit_hits >= 2

    found: List[DetectedQuestion] = []
    current: Optional[dict] = None
    last_num = 0
    nested_next = 0  # next expected number of a list nested inside a question
    prev_line = ""
    section_tag = ""
    used_labels: set[str] = set()

    def flush() -> None:
        nonlocal current
        if current is None:
            return
        text = _reflow(current["lines"])
        if len(text) >= _MIN_TEXT_CHARS:
            label = f"Q{current['num']}"
            if label in used_labels and current.get("section"):
                label = f"{current['section']} {label}"
            used_labels.add(label)
            found.append(
                DetectedQuestion(
                    number=label,
                    text=text,
                    page_number=current["page"],
                    ordinal=current["num"],
                )
            )
        current = None

    for page_idx, lines in enumerate(page_lines, start=1):
        for line in lines:
            marker = _match_marker(line, explicit_only)
            # Also look for plain "1." markers inside explicit-marker documents so
            # nested step lists are recognised (and kept inside their question).
            plain = marker if (marker and not marker[2]) else (
                _match_marker(line, False) if explicit_only and marker is None else None
            )
            accept = False
            if marker is not None:
                num, rest, is_explicit = marker
                if is_explicit:
                    accept = True
                elif nested_next and num == nested_next:
                    accept = False  # continues a numbered list inside the question
                elif current is None and last_num == 0:
                    # First question: any number (excerpts can start at Q69), but it
                    # must read like a question rather than a stray number.
                    accept = num in (1, 2) or len(rest.split()) >= 2
                elif last_num < num <= last_num + 2:
                    accept = True
                elif num == 1 and _SECTION_RE.match(prev_line or ""):
                    accept = True
            if accept and marker is not None:
                num, rest, _ = marker
                flush()
                current = {"num": num, "page": page_idx, "lines": [rest] if rest else [], "section": section_tag}
                last_num = num
                nested_next = 0
            elif plain is not None and current is not None:
                pnum = plain[0]
                if pnum == 1 or (nested_next and pnum == nested_next):
                    nested_next = pnum + 1
                current["lines"].append(line.strip())
            elif current is not None:
                if _SECTION_RE.match(line) and len(line.strip()) < 60:
                    # A new section heading ends the current question.
                    flush()
                else:
                    current["lines"].append(line.strip())
            sec = _SECTION_RE.match(line)
            if sec and len(line.strip()) < 60:
                tag_num = re.search(r"\b([0-9]+|[A-Z]|[IVX]+)\b", line[sec.end():])
                section_tag = sec.group(1)[0].upper() + (tag_num.group(1) if tag_num else "")
            prev_line = line
    flush()
    return found


def normalize_statement(text: str) -> str:
    """Whitespace/case-insensitive key used to spot questions already imported."""
    return re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()


def filter_new_questions(
    detected: Iterable[DetectedQuestion], existing_statements: Iterable[str]
) -> List[tuple[DetectedQuestion, bool]]:
    """Pair each detected question with ``already_exists`` against saved statements."""
    known = {normalize_statement(s) for s in existing_statements if s}
    out = []
    for q in detected:
        out.append((q, normalize_statement(q.text) in known))
    return out
