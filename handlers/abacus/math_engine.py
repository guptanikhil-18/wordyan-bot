"""
handlers/abacus/math_engine.py
------------------------------
Exact 50-Level Progressive Math Engine for Abacus:
- Guaranteed 100% integer answers (never decimal/float)
- Negative answers allowed naturally in mid/high levels (Lv 16+)
- Lv 1–10:  Basic +, -, simple 2-step arithmetic
- Lv 11–20: Multiplication, clean division, mixed 2–3 term BODMAS
- Lv 21–30: Brackets, squares/cubes, percentages, negative results, 3–4 term expressions
- Lv 31–40: Multi-step BODMAS with nested brackets, larger ×/÷, square roots, modulo/powers
- Lv 41–50: Expert mental math (complex BODMAS, clean fractions/decimals, √/² combos, missing-number)
"""

import ast
from fractions import Fraction
import math
import random
import re
from collections import deque
from typing import Tuple, Optional, Deque

_recent_questions: Deque[str] = deque(maxlen=150)
_PCT_RE = re.compile(r"(\d+)\s*%\s*of\b")


def _eval_fraction_expr(expr_str: str) -> Optional[int]:
    """Evaluates a math expression using exact Fractions and returns int if exact."""
    clean = (
        expr_str.replace("×", "*")
        .replace("÷", "/")
        .replace("−", "-")
        .replace("{", "(")
        .replace("}", ")")
        .replace("[", "(")
        .replace("]", ")")
        .replace("²", "**2")
        .replace("³", "**3")
        .replace(" mod ", " % ")
    )
    clean = _PCT_RE.sub(lambda m: f"({m.group(1)}/100)*", clean)

    # Replace √N with integer root if N is a perfect square
    while "√" in clean:
        idx = clean.index("√")
        end = idx + 1
        while end < len(clean) and clean[end].isdigit():
            end += 1
        num_str = clean[idx + 1 : end]
        if not num_str:
            return None
        val = int(num_str)
        root = math.isqrt(val)
        if root * root != val:
            return None
        clean = clean[:idx] + str(root) + clean[end:]

    try:
        node = ast.parse(clean, mode="eval")

        def _eval(n) -> Fraction:
            if isinstance(n, ast.Expression):
                return _eval(n.body)
            if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)):
                return Fraction(str(n.value))
            if isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.USub):
                return -_eval(n.operand)
            if isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.UAdd):
                return _eval(n.operand)
            if isinstance(n, ast.BinOp):
                left = _eval(n.left)
                right = _eval(n.right)
                if isinstance(n.op, ast.Add):
                    return left + right
                if isinstance(n.op, ast.Sub):
                    return left - right
                if isinstance(n.op, ast.Mult):
                    return left * right
                if isinstance(n.op, ast.Div):
                    if right == 0:
                        raise ValueError("Division by zero")
                    return left / right
                if isinstance(n.op, ast.Mod):
                    if right == 0 or left.denominator != 1 or right.denominator != 1:
                        raise ValueError("Invalid modulo")
                    return Fraction(int(left) % int(right))
                if isinstance(n.op, ast.Pow):
                    if right.denominator != 1 or int(right) < 0:
                        raise ValueError("Invalid exponent")
                    return left ** int(right)
            raise ValueError("Invalid AST")

        res = _eval(node)
        if res.denominator == 1:
            return int(res.numerator)
        return None
    except Exception:
        return None


def verify_exact_integer(expr_str: str, candidate_ans: Optional[int] = None) -> Optional[int]:
    """
    Evaluates expression and guarantees an exact integer result.
    Supports standard expressions as well as 'Find ?: <lhs> = <rhs>' missing-number puzzles.
    """
    stripped = expr_str.strip()
    if stripped.startswith("Find ?:"):
        if candidate_ans is None or "=" not in stripped:
            return None
        eq_body = stripped[len("Find ?:") :].strip()
        lhs_raw, rhs_raw = eq_body.split("=", 1)
        lhs_sub = lhs_raw.replace("?", str(candidate_ans))
        lhs_val = _eval_fraction_expr(lhs_sub)
        rhs_val = _eval_fraction_expr(rhs_raw.strip())
        if lhs_val is not None and rhs_val is not None and lhs_val == rhs_val:
            return candidate_ans
        return None

    return _eval_fraction_expr(stripped)


def _generate_exact_level(q: int) -> Tuple[str, int]:
    """Generates exact pattern & guaranteed integer answer for level q (1..50+)."""

    # ==================== LEVEL 1–10: BASIC +, -, SIMPLE 2-STEP ====================
    if q == 1:
        a, b = random.randint(2, 9), random.randint(2, 9)
        return f"{a} + {b}", a + b

    if q == 2:
        a = random.randint(4, 9)
        b = random.randint(1, a - 1)
        return f"{a} − {b}", a - b

    if q == 3:
        a = random.randint(12, 49)
        b = random.randint(2, 9)
        return (f"{a} + {b}", a + b) if random.random() < 0.5 else (f"{a} − {b}", a - b)

    if q == 4:
        a = random.randint(25, 89)
        b = random.randint(11, a - 2)
        return (f"{a} + {b}", a + b) if random.random() < 0.5 else (f"{a} − {b}", a - b)

    if q == 5:
        a = random.randint(20, 60)
        b = random.randint(10, 35)
        c = random.randint(5, 25)
        if a + b > c + 2 and random.random() < 0.5:
            return f"{a} + {b} − {c}", a + b - c
        return f"{a} + {b} + {c}", a + b + c

    if q == 6:
        a = random.randint(35, 85)
        b = random.randint(10, 30)
        c = random.randint(5, min(25, a - b - 1)) if a > b + 6 else 4
        return f"{a} − {b} + {c}", a - b + c

    if q == 7:
        a, b = random.randint(3, 12), random.randint(2, 10)
        return f"{a} × {b}", a * b

    if q == 8:
        b = random.randint(3, 9)
        ans = random.randint(3, 12)
        return f"{b * ans} ÷ {b}", ans

    if q == 9:
        a = random.randint(4, 20)
        b, c = random.randint(2, 9), random.randint(2, 8)
        return f"{a} + {b} × {c}", a + (b * c)

    if q == 10:
        b, c = random.randint(2, 9), random.randint(2, 8)
        prod = b * c
        a = prod + random.randint(3, 25)
        return f"{a} − {b} × {c}", a - prod

    # ==================== LEVEL 11–20: ×, CLEAN ÷, 2–3 TERM BODMAS ====================
    if q == 11:
        a = random.randint(12, 39)
        b = random.randint(3, 9)
        return f"{a} × {b}", a * b

    if q == 12:
        b = random.randint(3, 9)
        ans = random.randint(math.ceil(100 / b), 45)
        return f"{b * ans} ÷ {b}", ans

    if q == 13:
        c = random.randint(3, 9)
        b = c * random.randint(2, 8)
        a = random.randint(4, 15)
        if random.random() < 0.5:
            a, b = b, a
        return f"{a} × {b} ÷ {c}", (a * b) // c

    if q == 14:
        a = random.randint(12, 45)
        b, c = random.randint(4, 13), random.randint(3, 12)
        return f"{a} + {b} × {c}", a + (b * c)

    if q == 15:
        b, c = random.randint(4, 12), random.randint(3, 11)
        prod = b * c
        a = prod + random.randint(5, 35)
        return f"{a} − {b} × {c}", a - prod

    if q == 16:
        a = random.randint(8, 30)
        c = random.randint(3, 9)
        quot = random.randint(4, 16)
        return f"{a} + {c * quot} ÷ {c}", a + quot

    if q == 17:
        a, b = random.randint(4, 14), random.randint(3, 11)
        c, d = random.randint(4, 14), random.randint(3, 11)
        return f"{a} × {b} + {c} × {d}", (a * b) + (c * d)

    if q == 18:
        a, b = random.randint(5, 14), random.randint(4, 12)
        c, d = random.randint(4, 13), random.randint(3, 11)
        return f"{a} × {b} − {c} × {d}", (a * b) - (c * d)

    if q == 19:
        e = random.randint(3, 9)
        quot = random.randint(2, 12)
        b, c = random.randint(4, 13), random.randint(3, 11)
        a = random.randint(quot + 3, quot + 25)
        return f"{a} + {b} × {c} − {e * quot} ÷ {e}", a + (b * c) - quot

    if q == 20:
        a, b = random.randint(4, 12), random.randint(3, 10)
        c = random.randint(3, 9)
        quot = random.randint(3, 14)
        d = random.randint(5, 30)
        return f"{a} × {b} + {c * quot} ÷ {c} − {d}", (a * b) + quot - d

    # ==================== LEVEL 21–30: BRACKETS, POWERS, %, NEGATIVES ====================
    if q == 21:
        a = random.randint(5, 22)
        b = random.randint(3, 20)
        if a == b:
            a += 3
        c = random.randint(4, 12)
        if random.random() < 0.5:
            return f"({a} + {b}) × {c}", (a + b) * c
        return f"({a} − {b}) × {c}", (a - b) * c

    if q == 22:
        c = random.randint(3, 9)
        ans = random.randint(4, 16)
        total = c * ans
        a = random.randint(3, total - 3)
        b = total - a
        return f"({a} + {b}) ÷ {c}", ans

    if q == 23:
        if random.random() < 0.5:
            a = random.randint(4, 15)
            b = random.randint(10, 50)
            return f"{a}² + {b}", (a ** 2) + b
        a = random.randint(2, 6)
        b = random.randint(5, 35)
        return f"{a}³ − {b}", (a ** 3) - b

    if q == 24:
        if random.random() < 0.5:
            a, b = random.randint(3, 10), random.randint(2, 8)
            c = random.randint(5, 30)
            return f"({a} + {b})² − {c}", ((a + b) ** 2) - c
        a = random.randint(4, 12)
        b, c = random.randint(4, 14), random.randint(3, 12)
        return f"{a}² − {b} × {c}", (a ** 2) - (b * c)

    if q == 25:
        pct, step = random.choice([(10, 10), (20, 5), (25, 4), (30, 10), (40, 5), (50, 2), (75, 4)])
        base = step * random.randint(4, 30)
        extra = random.randint(5, 40)
        return f"{pct}% of {base} + {extra}", ((pct * base) // 100) + extra

    if q == 26:
        pct, step = random.choice([(10, 10), (20, 5), (25, 4), (50, 2)])
        total = step * random.randint(4, 24)
        a = random.randint(4, total - 4)
        b = total - a
        c = random.randint(8, 45)
        return f"{pct}% of ({a} + {b}) − {c}", ((pct * total) // 100) - c

    if q == 27:
        a, b = random.randint(5, 18), random.randint(4, 16)
        c, d = random.randint(4, 16), random.randint(3, 15)
        if a == b:
            a += 2
        if c == d:
            c += 2
        return f"({a} − {b}) × ({c} − {d})", (a - b) * (c - d)

    if q == 28:
        a = random.randint(5, 30)
        b = random.randint(6, 28)
        c = random.randint(4, 24)
        d = random.randint(3, 11)
        return f"[{a} + ({b} − {c})] × {d}", (a + (b - c)) * d

    if q == 29:
        a = random.randint(25, 85)
        b, c = random.randint(3, 12), random.randint(2, 10)
        d = random.randint(3, 8)
        e = random.randint(4, 13)
        return f"{{{a} − ({b} + {c}) × {d}}} + {e}²", (a - (b + c) * d) + (e ** 2)

    if q == 30:
        a = random.randint(3, 6)
        b = random.randint(3, 11)
        c, d = random.randint(3, 10), random.randint(3, 9)
        e = random.randint(5, 25)
        return f"({a}³ − {b}²) + {c} × {d} − {e}", (a ** 3 - b ** 2) + (c * d) - e

    # ==================== LEVEL 31–40: NESTED BRACKETS, √, MOD, POWERS ====================
    if q == 31:
        root_a = random.randint(4, 18)
        a = root_a ** 2
        b, c = random.randint(4, 16), random.randint(3, 12)
        d = random.randint(5, 35)
        return f"√{a} + {b} × {c} − {d}", root_a + (b * c) - d

    if q == 32:
        root_a = random.randint(4, 16)
        a = root_a ** 2
        b = random.randint(4, 14)
        c = random.randint(4, 12)
        return f"√{a} × {b} − {c}²", (root_a * b) - (c ** 2)

    if q == 33:
        e = random.randint(3, 11)
        ans = random.randint(6, 28)
        target = e * ans
        a, b = random.randint(5, 18), random.randint(4, 16)
        c = random.randint(4, 12)
        prod = (a + b) * c
        d = prod - target
        if d >= 0:
            return f"[({a} + {b}) × {c} − {d}] ÷ {e}", ans
        return f"[({a} + {b}) × {c} + {abs(d)}] ÷ {e}", ans

    if q == 34:
        e = random.randint(4, 12)
        ans = random.randint(8, 32)
        target = e * ans
        a, b = random.randint(6, 18), random.randint(4, 14)
        c = random.randint(3, 12)
        d = target - (a * b)
        if d >= 0:
            return f"{{({a} × {b}) + {d}}} ÷ {e}", ans
        return f"{{({a} × {b}) − {abs(d)}}} ÷ {e}", ans

    if q == 35:
        a, b = random.randint(7, 22), random.randint(5, 18)
        c = random.randint(4, 13)
        d = random.randint(4, 14)
        return f"({a} × {b}) mod {c} + {d}²", ((a * b) % c) + (d ** 2)

    if q == 36:
        a = random.randint(3, 8)
        b = random.randint(5, 15)
        c, d = random.randint(4, 13), random.randint(3, 11)
        e = random.randint(5, 30)
        return f"{a}³ mod {b} + {c} × {d} − {e}", ((a ** 3) % b) + (c * d) - e

    if q == 37:
        e = random.randint(3, 8)
        quot = random.randint(4, 20)
        target = e * quot
        b, c = random.randint(3, 10), random.randint(2, 9)
        d = random.randint(3, 7)
        sub_val = (b + c) * d
        needed_sq = target + sub_val
        start_a = max(6, math.isqrt(needed_sq) + 1)
        a = start_a
        for cand_a in range(start_a, start_a + 18):
            rem = (cand_a ** 2) - sub_val
            if rem > 0 and rem % e == 0:
                a = cand_a
                break
        else:
            a = random.randint(8, 15)
            rem_mod = (a ** 2) % e
            sub_val = rem_mod if rem_mod > 0 else e
            b = max(1, sub_val - 1)
            c = sub_val - b
            d = 1
        root_f = random.randint(3, 15)
        f = root_f ** 2
        ans = (((a ** 2) - ((b + c) * d)) // e) + root_f
        return f"[{a}² − ({b} + {c}) × {d}] ÷ {e} + √{f}", ans

    if q == 38:
        d = random.randint(3, 9)
        quot = random.randint(5, 22)
        target = d * quot
        a, b = random.randint(4, 11), random.randint(3, 9)
        sq = (a + b) ** 2
        c = sq - target
        e = random.randint(20, 75)
        f = random.randint(4, 13)
        if c >= 0:
            return f"{{({a} + {b})² − {c}}} ÷ {d} + ({e} mod {f})", quot + (e % f)
        return f"{{({a} + {b})² + {abs(c)}}} ÷ {d} + ({e} mod {f})", quot + (e % f)

    if q == 39:
        a, b = random.randint(8, 22), random.randint(6, 16)
        c = random.randint(5, 14)
        root_d = random.randint(4, 15)
        d = root_d ** 2
        e = random.randint(3, 11)
        return f"[({a} × {b}) − {c}²] + √{d} × {e}", ((a * b) - (c ** 2)) + (root_d * e)

    if q == 40:
        c = random.randint(3, 9)
        quot = random.randint(5, 20)
        target = c * quot
        a = random.randint(3, 7)
        b = target - (a ** 3)
        d = random.randint(6, 16)
        e = random.randint(5, 13)
        root_f = random.randint(4, 14)
        f = root_f ** 2
        if b >= 0:
            return f"({a}³ + {b}) ÷ {c} + ({d}² mod {e}) − √{f}", quot + ((d ** 2) % e) - root_f
        return f"({a}³ − {abs(b)}) ÷ {c} + ({d}² mod {e}) − √{f}", quot + ((d ** 2) % e) - root_f

    # ==================== LEVEL 41–50: EXPERT MENTAL MATH ====================
    if q == 41:
        a = 2 * random.randint(6, 28)
        b = 2 * random.randint(4, 18)
        c = random.randint(5, 30)
        ans = (a // 2) + ((3 * b) // 2) - c
        return f"0.5 × {a} + 1.5 × {b} − {c}", ans

    if q == 42:
        num, den = random.choice([(3, 4), (2, 3), (3, 5), (4, 5), (5, 6)])
        a = den * random.randint(3, 14)
        b, c = random.randint(4, 14), random.randint(3, 10)
        d = random.randint(6, 35)
        ans = ((num * a) // den) + (b * c) - d
        return f"({num} ÷ {den}) × {a} + {b} × {c} − {d}", ans

    if q == 43:
        ra, rb = random.randint(3, 14), random.randint(3, 14)
        c = random.randint(4, 14)
        d = random.randint(8, 45)
        return f"√{ra ** 2} × √{rb ** 2} + {c}² − {d}", (ra * rb) + (c ** 2) - d

    if q == 44:
        ra = random.randint(3, 12)
        b = random.randint(2, 8)
        c, d = random.randint(4, 15), random.randint(3, 12)
        re_val = random.randint(3, 15)
        return f"(√{ra ** 2} + {b})² − {c} × {d} + √{re_val ** 2}", ((ra + b) ** 2) - (c * d) + re_val

    if q == 45:
        x = random.randint(4, 24)
        a = random.randint(4, 16)
        b = random.randint(5, 40)
        if random.random() < 0.5:
            rhs = (a * x) + b
            return f"Find ?: {a} × ? + {b} = {rhs}", x
        rhs = (x + a) * b
        return f"Find ?: (? + {a}) × {b} = {rhs}", x

    if q == 46:
        x = random.randint(3, 18)
        a = random.randint(6, 16)
        b = random.randint(3, 12)
        c = random.randint(5, 30)
        rhs = (a ** 2) - (x * b) + c
        return f"Find ?: {a}² − (? × {b}) + {c} = {rhs}", x

    if q == 47:
        a = 2 * random.randint(3, 14)
        b = 2 * random.randint(2, 12)
        e = random.randint(3, 9)
        quot = random.randint(4, 18)
        c = e * random.randint(2, 6)
        d = (e * quot) // c if (e * quot) % c == 0 else None
        if d is None:
            c = e
            d = quot
        f = random.randint(4, 13)
        ans = (5 * (a + b)) // 2 - quot + (f ** 2)
        return f"2.5 × ({a} + {b}) − [({c} × {d}) ÷ {e}] + {f}²", ans

    if q == 48:
        ra = random.randint(4, 14)
        b = random.randint(3, 12)
        c = random.randint(3, 11)
        d = random.randint(3, 8)
        e = random.randint(5, 17)
        f = random.randint(6, 40)
        return f"{{(√{ra ** 2} + {b}) × {c}}} − ({d}³ mod {e}) + {f}", ((ra + b) * c) - ((d ** 3) % e) + f

    if q == 49:
        num, den = random.choice([(3, 4), (2, 3), (3, 5)])
        a, b = random.randint(3, 10), random.randint(2, 8)
        sq = (a + b) ** 2
        rem = sq % den
        c = rem + den * random.randint(0, 3)
        if c >= sq:
            c = rem
        rd = random.randint(4, 16)
        e = random.randint(5, 35)
        ans = ((num * (sq - c)) // den) + rd - e
        return f"({num} ÷ {den}) × [({a} + {b})² − {c}] + √{rd ** 2} − {e}", ans

    # Level 50 (and Overdrive Q51+): Master Boss expression
    scale = max(0, q - 50)
    e = random.randint(3, 9)
    quot = random.randint(6, 22 + scale * 2)
    target = e * quot
    b, c = random.randint(3, 11), random.randint(2, 9)
    d = random.randint(3, 8)
    sub_val = (b + c) * d
    needed_sq = target + sub_val
    start_a = max(7, math.isqrt(needed_sq) + 1)
    for cand_a in range(start_a, start_a + 20):
        rem = (cand_a ** 2) - sub_val
        if rem > 0 and rem % e == 0:
            a = cand_a
            break
    else:
        a = random.randint(9, 16)
        rem_mod = (a ** 2) % e
        sub_val = rem_mod if rem_mod > 0 else e
        b = max(1, sub_val - 1)
        c = sub_val - b
        d = 1

    rf = random.randint(4, 16)
    g = random.randint(3, 7)
    h = random.randint(4, 11)
    ans = (((a ** 2) - ((b + c) * d)) // e) + rf + ((g ** 3) % h)
    return f"[{a}² − ({b} + {c}) × {d}] ÷ {e} + √{rf ** 2} + ({g}³ mod {h})", ans


def generate_question(level: int) -> Tuple[str, int]:
    q_level = max(1, int(level))

    for _ in range(200):
        raw_expr, ans = _generate_exact_level(q_level)
        verified = verify_exact_integer(raw_expr, candidate_ans=ans)
        if verified is None or verified != ans:
            continue
        if q_level <= 15 and ans < 0:
            continue
        if raw_expr in _recent_questions:
            continue
        _recent_questions.append(raw_expr)
        if raw_expr.startswith("Find ?:"):
            return raw_expr, ans
        return f"{raw_expr} = ?", ans

    a, b = random.randint(10, 30), random.randint(5, 20)
    return f"{a} + {b} = ?", a + b
