"""
openLCA's formula interpreter, ported to Python for the tests.

A line-by-line port of olca-formula 2.0.1 (GreenDelta/olca-formula,
FormulaParser.jj and org.openlca.expressions.functions), the library
openLCA 2.x evaluates parameter and amount formulas with. The fake
client calculates with it, and the parity tests check that olcaBASIC
works a formula out to the same number openLCA would.

What it copies from openLCA:
- the text is read in lower case;
- precedence, lowest first: | || ; xor ; & && ; = == <> != < <= > >= ;
  + - ; * / div mod ; ^ (left to right) ; unary - and + ;
- a unary minus binds tighter than ^, so -2^2 is 4;
- values of a function are separated with ;
- a comparison, and(), or(), not(), true() and false() are true/false,
  not numbers: arithmetic on them is an error, and so is a formula
  whose value is one;
- Java's arithmetic: (int) cuts towards zero, Math.round takes halves
  up, div rounds both sides first, % keeps the sign of the dividend.
"""

import math
import random
import re


class FormulaError(Exception):
    pass


_TOKEN = re.compile(r"""
    (?P<ws>\s+)
  | (?P<num>(?:\d+(?:\.\d+)?|\.\d+|\d+\.)(?:e[+-]?\d+)?)
  | (?P<op>&&|\|\||<=|>=|==|!=|<>|[&|<>=+\-*/^(),;])
  | (?P<id>[a-z_$][a-z0-9_$]*)
""", re.VERBOSE)

_WORD_OPS = {"div", "mod", "xor"}


def _tokens(text):
    pos, out = 0, []
    while pos < len(text):
        m = _TOKEN.match(text, pos)
        if not m:
            raise FormulaError(f"lexical error at '{text[pos:]}'")
        pos = m.end()
        if m.group("ws"):
            continue
        if m.group("num"):
            out.append(("num", float(m.group("num"))))
        elif m.group("op"):
            out.append(("op", m.group("op")))
        else:
            word = m.group("id")
            out.append(("op", word) if word in _WORD_OPS else ("id", word))
    return out


def _jint(x):
    if math.isnan(x):
        return 0.0
    return float(max(-2147483648, min(2147483647, math.trunc(x))
                     if math.isfinite(x) else
                     (2147483647 if x > 0 else -2147483648)))


def _jround(x):
    return math.floor(x + 0.5)


def _d(v):
    if isinstance(v, bool) or not isinstance(v, float):
        raise FormulaError("Non-decimal argument for numeric operator")
    return v


def _b(v):
    if not isinstance(v, bool):
        raise FormulaError("a number is not a boolean")
    return v


def _div(a, b):
    a, b = _jround(_d(a)), _jround(_d(b))
    if b == 0:
        raise FormulaError("/ by zero")
    q = abs(a) // abs(b)
    return float(q if (a < 0) == (b < 0) else -q)


def _mod(a, b):
    a, b = _d(a), _d(b)
    if b == 0:
        return math.nan
    return math.fmod(a, b)


def _n(f):
    def g(*a):
        return 0.0 if not a else f([_d(x) for x in a])
    return g


_F1 = {
    "abs": abs, "ceil": lambda x: float(math.ceil(x)),
    "floor": lambda x: float(math.floor(x)),
    "frac": lambda x: x - _jint(x), "int": _jint, "trunc": _jint,
    "round": lambda x: float(_jround(x)), "sqr": lambda x: x * x,
    "sqrt": math.sqrt, "exp": math.exp, "ln": math.log, "log": math.log10,
    "lg": math.log10, "acos": math.acos, "arccos": math.acos,
    "asin": math.asin, "arcsin": math.asin, "atan": math.atan,
    "arctan": math.atan, "cos": math.cos, "cosh": math.cosh,
    "cotan": lambda x: 1 / math.tan(x), "cot": lambda x: 1 / math.tan(x),
    "sin": math.sin, "sinh": math.sinh, "tan": math.tan, "tanh": math.tanh,
}
_FN = {"avg": _n(lambda v: sum(v) / len(v)),
       "mean": _n(lambda v: sum(v) / len(v)),
       "min": _n(min), "max": _n(max), "sum": _n(sum)}
_F0 = {"pi": math.pi, "e": math.e}


class _Parser:
    def __init__(self, text, lookup):
        self.t = _tokens(text.lower())
        self.i = 0
        self.lookup = lookup
        self.dry = 0    # reading past an argument: no variable is looked up

    def peek(self, k=0):
        j = self.i + k
        return self.t[j] if j < len(self.t) else (None, None)

    def take(self, value=None):
        tok = self.peek()
        if value is not None and tok[1] != value:
            raise FormulaError(f"expected '{value}', got {tok[1]!r}")
        self.i += 1
        return tok

    def parse(self):
        v = self.or_()
        if self.i != len(self.t):
            raise FormulaError(f"unexpected {self.peek()[1]!r}")
        return v

    def or_(self):
        v = self.xor()
        while self.peek()[1] in ("|", "||"):
            self.take()
            w = self.xor()
            v = _b(v) | _b(w)
        return v

    def xor(self):
        v = self.and_()
        while self.peek()[1] == "xor":
            self.take()
            w = self.and_()
            v = _b(v) != _b(w)
        return v

    def and_(self):
        v = self.compare()
        while self.peek()[1] in ("&", "&&"):
            self.take()
            w = self.compare()
            v = _b(v) & _b(w)
        return v

    def compare(self):
        v = self.sum()
        while self.peek()[1] in ("<", "<=", "=", "==", "!=", "<>", ">",
                                 ">="):
            op = self.take()[1]
            w = self.sum()
            if type(v) is not type(w):
                raise FormulaError("Cannot compare things of different "
                                   "types")
            v = {"<": v < w, "<=": v <= w, "=": v == w, "==": v == w,
                 "!=": v != w, "<>": v != w, ">": v > w, ">=": v >= w}[op]
        return v

    def sum(self):
        v = self.term()
        while self.peek()[1] in ("+", "-"):
            op = self.take()[1]
            w = self.term()
            v = _d(v) + _d(w) if op == "+" else _d(v) - _d(w)
        return v

    def term(self):
        v = self.power()
        while self.peek()[1] in ("*", "/", "div", "mod"):
            op = self.take()[1]
            w = self.power()
            if op == "*":
                v = _d(v) * _d(w)
            elif op == "/":
                a, b = _d(v), _d(w)
                v = (a / b if b else
                     math.nan if a == 0 else math.copysign(math.inf, a))
            elif op == "div":
                v = _div(v, w)
            else:
                v = _mod(v, w)
        return v

    def power(self):
        v = self.unary()
        while self.peek()[1] == "^":
            self.take()
            w = self.unary()
            try:
                v = math.pow(_d(v), _d(w))
            except ValueError:
                v = math.nan
        return v

    def unary(self):
        if self.peek()[1] in ("-", "+"):
            op = self.take()[1]
            v = self.element()
            return -_d(v) if op == "-" else v
        return self.element()

    def element(self):
        kind, value = self.peek()
        if kind == "num":
            self.take()
            return value
        if kind == "id" and self.peek(1)[1] == "(":
            return self.function()
        if kind == "id":
            self.take()
            if self.dry:
                return 1.0
            v = self.lookup(value)
            if v is None:
                raise FormulaError(f"Unknown variable {value}")
            return float(v)
        if value == "(":
            self.take()
            v = self.or_()
            self.take(")")
            return v
        raise FormulaError(f"unexpected {value!r}")

    def function(self):
        name = self.take()[1]
        self.take("(")
        args = []
        if self.peek()[1] != ")":
            args.append(self._arg())
            while self.peek()[1] == ";":
                self.take()
                args.append(self._arg())
        self.take(")")
        return self.call(name, args)

    def _arg(self):
        # if() works out only the branch it takes: keep the position and
        # parse each argument lazily
        start = self.i
        self.dry += 1
        try:
            self.or_()
        except FormulaError as e:
            if "unexpected" in str(e) or "expected" in str(e):
                raise
        finally:
            self.dry -= 1
        end = self.i
        return (start, end)

    def _value(self, span):
        save = self.i
        self.i = span[0]
        v = self.or_()
        assert self.i == span[1]
        self.i = save
        return v

    def call(self, name, spans):
        n = len(spans)
        if name in ("if", "iff", "iif"):
            if n != 3:
                raise FormulaError("if requires 3 arguments")
            c = _b(self._value(spans[0]))
            return _d(self._value(spans[1] if c else spans[2]))
        args = [self._value(s) for s in spans]
        if name in _F1:
            if n != 1:
                raise FormulaError(f"{name} requires 1 arguments")
            try:
                return float(_F1[name](_d(args[0])))
            except (ValueError, ZeroDivisionError):
                return math.nan
        if name in _FN:
            return _FN[name](*args)
        if name in ("power", "pow", "ipower"):
            if n != 2:
                raise FormulaError(f"{name} requires 2 arguments")
            b = _d(args[1]) if name != "ipower" else _jint(_d(args[1]))
            try:
                return math.pow(_d(args[0]), b)
            except ValueError:
                return math.nan
        if name in _F0:
            return _F0[name]
        if name in ("random", "rand"):
            if n:
                raise FormulaError("rand takes no parameters")
            return random.random()
        if name in ("true", "false"):
            return name == "true"
        if name == "not":
            return False if not args else not _b(args[0])
        if name in ("and", "or"):
            if not args:
                raise FormulaError(f"{name} needs an argument")
            bs = [_b(a) for a in args]
            return all(bs) if name == "and" else any(bs)
        raise FormulaError(f"Nonexisting function name '{name}'")


def evaluate(formula: str, lookup=lambda name: None) -> float:
    """The number openLCA gives FORMULA. lookup(name) gives a
    parameter's value, or None if there is no such parameter."""
    try:
        v = _Parser(formula, lookup).parse()
    except FormulaError:
        raise
    except Exception as e:
        raise FormulaError(f"cannot evaluate '{formula}': {e}")
    if isinstance(v, bool) or not isinstance(v, float):
        raise FormulaError(f"The expression {formula} does not evaluate "
                           f"to a number.")
    return v
