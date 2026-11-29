"""Safe AST/recursive-descent scientific calculator engine (no eval/exec)."""
from __future__ import annotations

import math
from dataclasses import dataclass
from fractions import Fraction
from typing import Callable, Dict, List, Optional, Tuple


class CalcError(ValueError):
    """Domain or syntax error raised by the safe mathematical parser."""


@dataclass(frozen=True)
class CalcResult:
    value: float
    formatted: str
    fraction_text: str


@dataclass(frozen=True)
class _Token:
    kind: str   # NUM, IDENT, OP, LPAREN, RPAREN, COMMA, BANG, PERCENT, EOF
    value: str
    pos: int


_CONSTANTS: Dict[str, float] = {
    "pi": math.pi,
    "π": math.pi,
    "e": math.e,
}

_SUPERSCRIPTS = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹", "0123456789")


def _clean_float(val: float) -> float:
    if not math.isfinite(val):
        raise CalcError("Result is undefined or out of range")
    if abs(val) < 1e-13:
        return 0.0
    # Snap near-integer values introduced by degrees trig/log FP rounding (e.g. 0.9999999999999999)
    nearest = round(val)
    if abs(val - nearest) < 1e-12:
        return float(nearest)
    return val


def format_number(val: float) -> str:
    """Format a float cleanly for calculator display."""
    cleaned = _clean_float(val)
    if cleaned == 0.0:
        return "0"
    if abs(cleaned) >= 1e12 or (0 < abs(cleaned) < 1e-9):
        text = f"{cleaned:.10e}"
        mantissa, exp = text.split("e")
        mantissa = mantissa.rstrip("0").rstrip(".")
        return f"{mantissa}e{int(exp)}"
    if float(cleaned).is_integer() and abs(cleaned) < 1e15:
        return str(int(round(cleaned)))
    return f"{cleaned:.12g}"


def format_fraction(val: float, max_denominator: int = 10000) -> str:
    """Convert a decimal number into a simplified exact/approximate fraction string."""
    cleaned = _clean_float(val)
    if float(cleaned).is_integer():
        return str(int(round(cleaned)))
    frac = Fraction(cleaned).limit_denominator(max_denominator)
    if frac.denominator == 1:
        return str(frac.numerator)
    return f"{frac.numerator}/{frac.denominator}"


def _tokenize(raw: str) -> List[_Token]:
    text = raw.strip()
    if not text:
        raise CalcError("Enter an expression")

    # Normalize common unicode math symbols cleanly
    text = (
        text.replace("×", "*")
        .replace("÷", "/")
        .replace("−", "-")
        .replace("–", "-")
        .replace("**", "^")
        .replace("√", "sqrt")
        .replace("π", " pi ")
        .replace("²", "^2")
        .replace("³", "^3")
    )

    tokens: List[_Token] = []
    i = 0
    n = len(text)

    while i < n:
        ch = text[i]
        if ch.isspace():
            i += 1
            continue

        if ch.isdigit() or (ch == "." and i + 1 < n and text[i + 1].isdigit()):
            start = i
            has_dot = False
            while i < n and (text[i].isdigit() or (text[i] == "." and not has_dot)):
                if text[i] == ".":
                    has_dot = True
                i += 1
            # Optional scientific exponent e.g. 1.5e-3 or 2E+4
            if i < n and text[i] in ("e", "E"):
                exp_idx = i + 1
                if exp_idx < n and text[exp_idx] in ("+", "-"):
                    exp_idx += 1
                if exp_idx < n and text[exp_idx].isdigit():
                    i = exp_idx
                    while i < n and text[i].isdigit():
                        i += 1
            tokens.append(_Token("NUM", text[start:i], start))
            continue

        if ch.isalpha() or ch == "_":
            start = i
            while i < n and (text[i].isalnum() or text[i] == "_"):
                i += 1
            ident = text[start:i]
            # Normalize sin⁻¹ / cos⁻¹ / tan⁻¹ if followed by ^-1 pattern
            tokens.append(_Token("IDENT", ident, start))
            continue

        if ch == "(":
            tokens.append(_Token("LPAREN", ch, i))
            i += 1
        elif ch == ")":
            tokens.append(_Token("RPAREN", ch, i))
            i += 1
        elif ch == ",":
            tokens.append(_Token("COMMA", ch, i))
            i += 1
        elif ch == "!":
            tokens.append(_Token("BANG", ch, i))
            i += 1
        elif ch == "%":
            tokens.append(_Token("PERCENT", ch, i))
            i += 1
        elif ch in "+-*/^":
            tokens.append(_Token("OP", ch, i))
            i += 1
        else:
            raise CalcError(f"Unsupported symbol '{ch}' at position {i + 1}")

    tokens.append(_Token("EOF", "", n))
    return _insert_implicit_multiplication(tokens)


def _insert_implicit_multiplication(tokens: List[_Token]) -> List[_Token]:
    """Insert '*' between adjacent value-ending and value-starting tokens (e.g. 2pi, 3(4+1))."""
    if len(tokens) <= 1:
        return tokens

    out: List[_Token] = []
    for idx, tok in enumerate(tokens[:-1]):
        out.append(tok)
        nxt = tokens[idx + 1]

        prev_ends_value = (
            tok.kind in ("NUM", "RPAREN", "BANG")
            or (tok.kind == "IDENT" and tok.value.lower() in ("pi", "e", "ans") and nxt.kind != "LPAREN")
        )
        # Note: a function IDENT before '(' is a call f(...), NOT multiplication
        if tok.kind == "IDENT" and tok.value.lower() not in ("pi", "e", "ans", "mod"):
            prev_ends_value = False

        next_starts_value = nxt.kind in ("NUM", "LPAREN", "IDENT") and nxt.value.lower() != "mod"
        if prev_ends_value and next_starts_value:
            out.append(_Token("OP", "*", tok.pos))

    out.append(tokens[-1])
    return out


class _Parser:
    def __init__(self, tokens: List[_Token], angle_mode: str, ans: float) -> None:
        self._tokens = tokens
        self._pos = 0
        self._deg = angle_mode.upper() == "DEG"
        self._ans = ans
        self._funcs: Dict[str, Tuple[int, Callable[..., float]]] = {
            "sin": (1, self._sin),
            "cos": (1, self._cos),
            "tan": (1, self._tan),
            "asin": (1, self._asin),
            "arcsin": (1, self._asin),
            "acos": (1, self._acos),
            "arccos": (1, self._acos),
            "atan": (1, self._atan),
            "arctan": (1, self._atan),
            "sinh": (1, self._sinh),
            "cosh": (1, self._cosh),
            "tanh": (1, self._tanh),
            "asinh": (1, math.asinh),
            "acosh": (1, self._acosh),
            "atanh": (1, self._atanh),
            "log": (1, self._log10),
            "ln": (1, self._ln),
            "log2": (1, self._log2),
            "sqrt": (1, self._sqrt),
            "cbrt": (1, self._cbrt),
            "exp": (1, self._exp),
            "abs": (1, abs),
            "fact": (1, self._factorial),
            "pow": (2, self._pow),
            "mod": (2, self._mod),
            "ncr": (2, self._ncr),
            "npr": (2, self._npr),
        }

    def _peek(self) -> _Token:
        return self._tokens[self._pos]

    def _peek_next(self) -> _Token:
        if self._pos + 1 < len(self._tokens):
            return self._tokens[self._pos + 1]
        return self._tokens[-1]

    def _advance(self) -> _Token:
        tok = self._tokens[self._pos]
        self._pos += 1
        return tok

    def parse(self) -> float:
        val = self._expr()
        if self._peek().kind != "EOF":
            tok = self._peek()
            raise CalcError(f"Unexpected token '{tok.value}' at position {tok.pos + 1}")
        return _clean_float(val)

    def _expr(self) -> float:
        val = self._term()
        while self._peek().kind == "OP" and self._peek().value in ("+", "-"):
            op = self._advance().value
            rhs = self._term()
            val = (val + rhs) if op == "+" else (val - rhs)
        return val

    def _term(self) -> float:
        val = self._unary()
        while True:
            tok = self._peek()
            if tok.kind == "OP" and tok.value in ("*", "/"):
                self._advance()
                rhs = self._unary()
                if tok.value == "*":
                    val = val * rhs
                else:
                    if rhs == 0.0:
                        raise CalcError("Cannot divide by zero")
                    val = val / rhs
            elif tok.kind == "IDENT" and tok.value.lower() == "mod":
                self._advance()
                rhs = self._unary()
                val = self._mod(val, rhs)
            elif tok.kind == "PERCENT" and self._starts_primary(self._peek_next()):
                # Binary modulo e.g. `10 % 3`
                self._advance()
                rhs = self._unary()
                val = self._mod(val, rhs)
            else:
                break
        return val

    @staticmethod
    def _starts_primary(tok: _Token) -> bool:
        if tok.kind in ("NUM", "LPAREN"):
            return True
        if tok.kind == "IDENT" and tok.value.lower() != "mod":
            return True
        if tok.kind == "OP" and tok.value in ("+", "-"):
            return True
        return False

    def _unary(self) -> float:
        tok = self._peek()
        if tok.kind == "OP" and tok.value in ("+", "-"):
            self._advance()
            val = self._unary()
            return -val if tok.value == "-" else val
        return self._power()

    def _power(self) -> float:
        base = self._postfix()
        if self._peek().kind == "OP" and self._peek().value == "^":
            self._advance()
            # Right-associative: 2^3^2 = 512, and -2^2 = -(2^2) = -4
            exp = self._unary()
            return self._pow(base, exp)
        return base

    def _postfix(self) -> float:
        val = self._primary()
        while True:
            tok = self._peek()
            if tok.kind == "BANG":
                self._advance()
                val = self._factorial(val)
            elif tok.kind == "PERCENT" and not self._starts_primary(self._peek_next()):
                # Postfix percentage e.g. 50% -> 0.5
                self._advance()
                val = val / 100.0
            else:
                break
        return val

    def _primary(self) -> float:
        tok = self._peek()
        if tok.kind == "NUM":
            self._advance()
            try:
                return float(tok.value)
            except ValueError as exc:
                raise CalcError(f"Invalid number '{tok.value}'") from exc

        if tok.kind == "LPAREN":
            self._advance()
            val = self._expr()
            if self._peek().kind != "RPAREN":
                raise CalcError("Missing closing parenthesis ')'")
            self._advance()
            return val

        if tok.kind == "IDENT":
            name = tok.value.lower()
            self._advance()
            if name == "ans":
                return self._ans
            if name in _CONSTANTS:
                return _CONSTANTS[name]
            if name in self._funcs:
                arity, fn = self._funcs[name]
                if self._peek().kind != "LPAREN":
                    raise CalcError(f"Expected '(' after function '{name}'")
                self._advance()
                args: List[float] = []
                if self._peek().kind != "RPAREN":
                    args.append(self._expr())
                    while self._peek().kind == "COMMA":
                        self._advance()
                        args.append(self._expr())
                if self._peek().kind != "RPAREN":
                    raise CalcError(f"Missing ')' after '{name}(...)'")
                self._advance()
                if len(args) != arity:
                    raise CalcError(f"'{name}' expects {arity} argument(s), got {len(args)}")
                return fn(*args)
            raise CalcError(f"Unknown identifier '{tok.value}'")

        raise CalcError("Unexpected end or syntax error in expression")

    # ─── Math Function Implementations ──────────────────────────────────────

    def _to_rad(self, x: float) -> float:
        return math.radians(x) if self._deg else x

    def _from_rad(self, rad: float) -> float:
        return math.degrees(rad) if self._deg else rad

    def _sin(self, x: float) -> float:
        return math.sin(self._to_rad(x))

    def _cos(self, x: float) -> float:
        return math.cos(self._to_rad(x))

    def _tan(self, x: float) -> float:
        if self._deg:
            mod = x % 180.0
            if abs(mod - 90.0) < 1e-11:
                raise CalcError("tan undefined at odd multiples of 90°")
        else:
            k = (x - math.pi / 2.0) / math.pi
            if abs(k - round(k)) < 1e-11:
                raise CalcError("tan undefined at odd multiples of π/2")
        return math.tan(self._to_rad(x))

    def _asin(self, x: float) -> float:
        if abs(x) > 1.0 + 1e-12:
            raise CalcError("asin domain error: input must be in [-1, 1]")
        clamped = max(-1.0, min(1.0, x))
        return self._from_rad(math.asin(clamped))

    def _acos(self, x: float) -> float:
        if abs(x) > 1.0 + 1e-12:
            raise CalcError("acos domain error: input must be in [-1, 1]")
        clamped = max(-1.0, min(1.0, x))
        return self._from_rad(math.acos(clamped))

    def _atan(self, x: float) -> float:
        return self._from_rad(math.atan(x))

    @staticmethod
    def _sinh(x: float) -> float:
        try:
            return math.sinh(x)
        except OverflowError as exc:
            raise CalcError("Hyperbolic sine overflow") from exc

    @staticmethod
    def _cosh(x: float) -> float:
        try:
            return math.cosh(x)
        except OverflowError as exc:
            raise CalcError("Hyperbolic cosine overflow") from exc

    @staticmethod
    def _tanh(x: float) -> float:
        return math.tanh(x)

    @staticmethod
    def _acosh(x: float) -> float:
        if x < 1.0:
            raise CalcError("acosh domain error: input must be >= 1")
        return math.acosh(x)

    @staticmethod
    def _atanh(x: float) -> float:
        if abs(x) >= 1.0:
            raise CalcError("atanh domain error: |input| must be < 1")
        return math.atanh(x)

    @staticmethod
    def _log10(x: float) -> float:
        if x <= 0.0:
            raise CalcError("log domain error: input must be > 0")
        return math.log10(x)

    @staticmethod
    def _ln(x: float) -> float:
        if x <= 0.0:
            raise CalcError("ln domain error: input must be > 0")
        return math.log(x)

    @staticmethod
    def _log2(x: float) -> float:
        if x <= 0.0:
            raise CalcError("log2 domain error: input must be > 0")
        return math.log2(x)

    @staticmethod
    def _sqrt(x: float) -> float:
        if x < 0.0:
            raise CalcError("Square root of negative number is not real")
        return math.sqrt(x)

    @staticmethod
    def _cbrt(x: float) -> float:
        return math.copysign(abs(x) ** (1.0 / 3.0), x)

    @staticmethod
    def _exp(x: float) -> float:
        try:
            return math.exp(x)
        except OverflowError as exc:
            raise CalcError("Exponent overflow") from exc

    @staticmethod
    def _pow(base: float, exp: float) -> float:
        if base == 0.0 and exp < 0.0:
            raise CalcError("Zero cannot be raised to a negative power")
        if base < 0.0 and not float(exp).is_integer():
            raise CalcError("Fractional power of negative number is not real")
        try:
            return float(math.pow(base, exp))
        except OverflowError as exc:
            raise CalcError("Power overflow") from exc

    @staticmethod
    def _mod(a: float, b: float) -> float:
        if b == 0.0:
            raise CalcError("Modulus divisor cannot be zero")
        return math.fmod(a, b)

    @staticmethod
    def _factorial(x: float) -> float:
        if x < 0.0 or not float(x).is_integer():
            raise CalcError("Factorial is only defined for non-negative integers")
        n = int(round(x))
        if n > 170:
            raise CalcError("Factorial overflow (max 170!)")
        return float(math.factorial(n))

    @staticmethod
    def _ncr(n_val: float, r_val: float) -> float:
        if n_val < 0 or r_val < 0 or not float(n_val).is_integer() or not float(r_val).is_integer():
            raise CalcError("nCr requires non-negative integers")
        n, r = int(round(n_val)), int(round(r_val))
        if r > n:
            return 0.0
        return float(math.comb(n, r))

    @staticmethod
    def _npr(n_val: float, r_val: float) -> float:
        if n_val < 0 or r_val < 0 or not float(n_val).is_integer() or not float(r_val).is_integer():
            raise CalcError("nPr requires non-negative integers")
        n, r = int(round(n_val)), int(round(r_val))
        if r > n:
            return 0.0
        return float(math.perm(n, r))


def evaluate_expression(
    expression: str,
    angle_mode: str = "DEG",
    ans: float = 0.0,
) -> CalcResult:
    """Safely evaluate a scientific mathematical expression without eval()."""
    if angle_mode.upper() not in ("DEG", "RAD"):
        raise CalcError(f"Unsupported angle mode: {angle_mode}")
    tokens = _tokenize(expression)
    val = _Parser(tokens, angle_mode=angle_mode, ans=ans).parse()
    return CalcResult(
        value=val,
        formatted=format_number(val),
        fraction_text=format_fraction(val),
    )
