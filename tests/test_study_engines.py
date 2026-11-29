"""Unit tests for Scientific Calculator AST engine, Formula renderer, and C code formatter."""
from __future__ import annotations

import math

import pytest

from utils.code_formatter import detect_language_from_filename, format_c_code
from utils.formula_renderer import render_formula_pixmap, render_formula_svg
from utils.math_engine import CalcError, evaluate_expression


def test_calculator_precedence_percent_and_mod():
    assert evaluate_expression("2 + 3 * 4").value == pytest.approx(14.0)
    assert evaluate_expression("(2 + 3) * 4").value == pytest.approx(20.0)
    assert evaluate_expression("-2^2").value == pytest.approx(-4.0)
    assert evaluate_expression("(-2)^2").value == pytest.approx(4.0)
    assert evaluate_expression("2^3^2").value == pytest.approx(512.0)
    assert evaluate_expression("50%").value == pytest.approx(0.5)
    assert evaluate_expression("200 * 15%").value == pytest.approx(30.0)
    assert evaluate_expression("17 mod 5").value == pytest.approx(2.0)
    assert evaluate_expression("17 % 5").value == pytest.approx(2.0)


def test_calculator_deg_and_rad_trig_and_inverse():
    assert evaluate_expression("sin(30)", angle_mode="DEG").value == pytest.approx(0.5)
    assert evaluate_expression("cos(60)", angle_mode="DEG").value == pytest.approx(0.5)
    assert evaluate_expression("tan(45)", angle_mode="DEG").value == pytest.approx(1.0)
    assert evaluate_expression("asin(0.5)", angle_mode="DEG").value == pytest.approx(30.0)
    assert evaluate_expression("acos(0.5)", angle_mode="DEG").value == pytest.approx(60.0)
    assert evaluate_expression("atan(1)", angle_mode="DEG").value == pytest.approx(45.0)

    assert evaluate_expression("sin(pi/6)", angle_mode="RAD").value == pytest.approx(0.5)
    assert evaluate_expression("cos(pi/3)", angle_mode="RAD").value == pytest.approx(0.5)
    assert evaluate_expression("atan(1)", angle_mode="RAD").value == pytest.approx(math.pi / 4.0)


def test_calculator_scientific_functions_constants_ans_and_fractions():
    assert evaluate_expression("sinh(0) + cosh(0) + tanh(0)").value == pytest.approx(1.0)
    assert evaluate_expression("log(1000)").value == pytest.approx(3.0)
    assert evaluate_expression("ln(e^4)").value == pytest.approx(4.0)
    assert evaluate_expression("sqrt(144) + 5!").value == pytest.approx(132.0)
    assert evaluate_expression("0!").value == pytest.approx(1.0)
    assert evaluate_expression("2pi", angle_mode="RAD").value == pytest.approx(2 * math.pi)
    res = evaluate_expression("3 / 4")
    assert res.fraction_text == "3/4"
    ans_res = evaluate_expression("Ans * 8", ans=res.value)
    assert ans_res.formatted == "6"


def test_calculator_errors_rejected_safely():
    for expr, mode in [
        ("1 / 0", "DEG"),
        ("sqrt(-9)", "DEG"),
        ("log(0)", "DEG"),
        ("ln(-2)", "DEG"),
        ("tan(90)", "DEG"),
        ("asin(2)", "DEG"),
        ("3.5!", "DEG"),
        ("(2 + 3", "DEG"),
        ("__import__('os')", "DEG"),
    ]:
        with pytest.raises(CalcError):
            evaluate_expression(expr, angle_mode=mode)


def test_formula_svg_and_pixmap_render(qapp):
    svg = render_formula_svg(r"\frac{-b \pm \sqrt{b^2 - 4ac}}{2a}", color="#F8FAFC")
    assert svg is not None and b"<svg" in svg
    pm = render_formula_pixmap(r"V_{BE} = 0.7V", color="#0F172A")
    assert pm is not None and not pm.isNull()


def test_c_code_formatter_preserves_semantics_and_indents():
    messy = "#include <stdio.h>\nint main() {\nint arr[] = {1,2,3};\nfor(int i=0;i<3;i++){\nprintf(\"%d\\n\", arr[i]);\n}\nreturn 0;\n}"
    formatted = format_c_code(messy)
    assert "#include <stdio.h>\n" in formatted
    assert "    int arr[] = {1,2,3};" in formatted
    assert "        printf(" in formatted
    assert detect_language_from_filename("array_len.c") == "c"
    assert detect_language_from_filename("helper.py") == "python"
