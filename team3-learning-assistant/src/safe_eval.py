"""Безопасно изчисляване на аритметични изрази (за програмната проверка на числови отговори)."""
from __future__ import annotations

import ast
import math
import operator
import re

_BIN = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
        ast.Div: operator.truediv, ast.Pow: operator.pow, ast.Mod: operator.mod, ast.FloorDiv: operator.floordiv}
_UN = {ast.UAdd: operator.pos, ast.USub: operator.neg}
_FUNCS = {n: getattr(math, n) for n in ("sqrt", "sin", "cos", "tan", "asin", "acos", "atan", "log", "log10",
                                        "log2", "exp", "radians", "degrees", "fabs")}
_FUNCS["abs"] = abs
_CONST = {"pi": math.pi, "e": math.e}


def safe_eval(expr: str) -> float:
    expr = expr.strip().replace("^", "**").replace("×", "*").replace("·", "*").replace(",", ".")
    tree = ast.parse(expr, mode="eval")

    def ev(n):
        if isinstance(n, ast.Expression):
            return ev(n.body)
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)) and not isinstance(n.value, bool):
            return n.value
        if isinstance(n, ast.BinOp) and type(n.op) in _BIN:
            a, b = ev(n.left), ev(n.right)
            if isinstance(n.op, ast.Pow) and abs(b) > 100:
                raise ValueError("твърде голяма степен")
            return _BIN[type(n.op)](a, b)
        if isinstance(n, ast.UnaryOp) and type(n.op) in _UN:
            return _UN[type(n.op)](ev(n.operand))
        if isinstance(n, ast.Name) and n.id in _CONST:
            return _CONST[n.id]
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in _FUNCS and not n.keywords:
            return _FUNCS[n.func.id](*[ev(a) for a in n.args])
        raise ValueError(f"недопустим елемент в израза: {ast.dump(n)[:40]}")

    return float(ev(tree))


_NUM = re.compile(r"[-+−]?\d+(?:[.,]\d+)?(?:\s?[eE][-+]?\d+)?")


def first_number(text: str) -> float | None:
    """Първото число в текст (напр. '3,6 MJ' -> 3.6; '1 150 W' -> 1150)."""
    t = str(text).replace(" ", " ").replace(" ", " ").replace("−", "-")
    t = re.sub(r"(?<=\d) (?=\d{3}(?!\d))", "", t)  # групиране по хиляди
    m = _NUM.search(t)
    if not m:
        return None
    try:
        return float(m.group(0).replace(",", ".").replace(" ", ""))
    except ValueError:
        return None


def close(a: float, b: float, rel: float = 0.02) -> bool:
    return abs(a - b) <= max(rel * max(abs(a), abs(b)), 1e-9)
