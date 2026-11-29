"""Code formatting utilities and language helpers for the PPS Coding Workspace."""
from __future__ import annotations

from pathlib import Path


def detect_language_from_filename(filename: str) -> str:
    ext = Path(filename or "").suffix.lower()
    return {
        ".c": "c",
        ".h": "c",
        ".cpp": "cpp",
        ".cc": "cpp",
        ".hpp": "cpp",
        ".py": "python",
        ".txt": "text",
    }.get(ext, "c")


def format_c_code(code: str, indent_size: int = 4) -> str:
    """Apply clean brace-based indentation to pasted C/C++ code while preserving literals and preprocessor directives."""
    if not code or not code.strip():
        return code

    indent = 0
    in_block_comment = False
    formatted_lines: list[str] = []
    unit = " " * indent_size

    for raw_line in code.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        stripped = raw_line.strip()
        if not stripped:
            if formatted_lines and formatted_lines[-1] != "":
                formatted_lines.append("")
            continue

        # Keep preprocessor directives flush left
        if stripped.startswith("#") and not in_block_comment:
            formatted_lines.append(stripped)
            continue

        leading_close = stripped.startswith("}")
        effective_indent = max(0, indent - (1 if leading_close else 0))

        # Handle switch/case label slight outdent by 1 level cleanly if inside block
        if (stripped.startswith("case ") or stripped.startswith("default:")) and effective_indent > 0:
            formatted_lines.append(f"{unit * (effective_indent - 1)}{stripped}")
        else:
            formatted_lines.append(f"{unit * effective_indent}{stripped}")

        # Count braces outside string literals, char literals, and comments
        i = 0
        n = len(stripped)
        in_str = False
        in_char = False
        delta = 0
        while i < n:
            ch = stripped[i]
            nxt = stripped[i + 1] if i + 1 < n else ""
            if in_block_comment:
                if ch == "*" and nxt == "/":
                    in_block_comment = False
                    i += 2
                    continue
                i += 1
                continue
            if not in_str and not in_char:
                if ch == "/" and nxt == "/":
                    break
                if ch == "/" and nxt == "*":
                    in_block_comment = True
                    i += 2
                    continue
                if ch == '"':
                    in_str = True
                elif ch == "'":
                    in_char = True
                elif ch == "{":
                    delta += 1
                elif ch == "}":
                    delta -= 1
            elif in_str:
                if ch == "\\":
                    i += 2
                    continue
                if ch == '"':
                    in_str = False
            elif in_char:
                if ch == "\\":
                    i += 2
                    continue
                if ch == "'":
                    in_char = False
            i += 1

        indent = max(0, indent + delta)

    return "\n".join(formatted_lines).rstrip() + "\n"
