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

    # ==================== LEVEL 1–5: ADD / SUB (EXACT ORIGINAL) ====================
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
        a = random.randint(25, 65)
        b = random.randint(10, 35)
        c = random.randint(10, 30)
        op1 = random.choice(["+", "−"])
        mid = a + b if op1 == "+" else a - b
        if mid > c + 2 and random.random() < 0.5:
            return f"{a} {op1} {b} − {c}", mid - c
        return f"{a} {op1} {b} + {c}", mid + c

    # ==================== LEVEL 6–10: MULTIPLY / DIVIDE (EXACT ORIGINAL) ====================
    if q == 6:
        a, b = random.randint(3, 10), random.randint(2, 10)
        return f"{a} × {b}", a * b

    if q == 7:
        b = random.randint(3, 9)
        ans = random.randint(3, 12)
        return f"{b * ans} ÷ {b}", ans

    if q == 8:
        a = random.randint(12, 39)
        b = random.randint(3, 9)
        return f"{a} × {b}", a * b

    if q == 9:
        b = random.randint(3, 9)
        ans = random.randint(math.ceil(100 / b), 45)
        return f"{b * ans} ÷ {b}", ans

    if q == 10:
        c = random.randint(3, 9)
        b = c * random.randint(2, 8)
        a = random.randint(4, 15)
        if random.random() < 0.5:
            a, b = b, a
        return f"{a} × {b} ÷ {c}", (a * b) // c

    # ==================== LEVEL 11–15: BINA BRACKET BODMAS (EXACT ORIGINAL) ====================
    if q == 11:
        a = random.randint(5, 20)
        b = random.randint(3, 12)
        c = random.randint(3, 12)
        return f"{a} + {b} × {c}", a + (b * c)

    if q == 12:
        b = random.randint(3, 11)
        c = random.randint(3, 10)
        prod = b * c
        a = prod + random.randint(4, 25)
        return f"{a} − {b} × {c}", a - prod

    if q == 13:
        a = random.randint(6, 25)
        c = random.randint(3, 9)
        quot = random.randint(3, 14)
        return f"{a} + {c * quot} ÷ {c}", a + quot

    if q == 14:
        a, b = random.randint(4, 14), random.randint(3, 11)
        c, d = random.randint(4, 14), random.randint(3, 11)
        return f"{a} × {b} + {c} × {d}", (a * b) + (c * d)

    if q == 15:
        e = random.randint(3, 9)
        quot = random.randint(2, 12)
        b = random.randint(4, 13)
        c = random.randint(3, 11)
        a = random.randint(quot + 3, quot + 25)
        return f"{a} + {b} × {c} − {e * quot} ÷ {e}", a + (b * c) - quot

    # ==================== LEVEL 16–20: SINGLE BRACKET (EXACT ORIGINAL) ====================
    if q == 16:
        a, b = random.randint(6, 20), random.randint(4, 18)
        c = random.randint(3, 11)
        return f"({a} + {b}) × {c}", (a + b) * c

    if q == 17:
        a = random.randint(5, 22)
        b = random.randint(3, 20)
        if a == b:
            a += 3
        c = random.randint(4, 12)
        return f"({a} − {b}) × {c}", (a - b) * c

    if q == 18:
        c = random.randint(3, 9)
        ans = random.randint(4, 15)
        total = c * ans
        a = random.randint(3, total - 3)
        b = total - a
        return f"({a} + {b}) ÷ {c}", ans

    if q == 19:
        a = random.randint(4, 12)
        b, c = random.randint(4, 14), random.randint(3, 12)
        d = random.randint(8, 55)
        return f"{a} × ({b} + {c}) − {d}", a * (b + c) - d

    if q == 20:
        a, b = random.randint(5, 18), random.randint(4, 16)
        c = random.randint(4, 16)
        d = random.randint(3, 15)
        if c == d:
            c += 2
        return f"({a} + {b}) × ({c} − {d})", (a + b) * (c - d)

    # ==================== LEVEL 21–25: POWERS + NESTED BRACKET (EXACT ORIGINAL) ====================
    if q == 21:
        a = random.randint(3, 15)
        b = random.randint(5, 45)
        return f"{a}² + {b}", (a ** 2) + b

    if q == 22:
        a = random.randint(3, 10)
        b = random.randint(2, 8)
        return f"({a} + {b})²", (a + b) ** 2

    if q == 23:
        a = random.randint(4, 14)
        b = random.randint(4, 15)
        c = random.randint(3, 12)
        return f"{a}² + {b} × {c}", (a ** 2) + (b * c)

    if q == 24:
        d = random.randint(3, 9)
        ans = random.randint(5, 22)
        total = d * ans
        b = random.randint(3, 10)
        c = random.randint(2, max(3, (total - 4) // b))
        a = total - (b * c)
        return f"{{{a} + ({b} × {c})}} ÷ {d}", ans

    if q == 25:
        a = random.randint(5, 30)
        b = random.randint(6, 28)
        c = random.randint(4, 24)
        d = random.randint(3, 11)
        return f"[{a} + ({b} − {c})] × {d}", (a + (b - c)) * d

    # ==================== LEVEL 26–30: ADVANCED (EXACT ORIGINAL) ====================
    if q == 26:
        root_a = random.randint(3, 16)
        a = root_a ** 2
        b = random.randint(4, 16)
        c = random.randint(3, 12)
        return f"√{a} + {b} × {c}", root_a + (b * c)

    if q == 27:
        a = random.randint(5, 14)
        b = random.randint(4, 12)
        c = random.randint(5, 16)
        d = random.randint(4, 14)
        return f"{a}² + {b}² − {c} × {d}", (a ** 2) + (b ** 2) - (c * d)

    if q == 28:
        e = random.randint(3, 9)
        ans = random.randint(5, 25)
        target = e * ans
        a, b = random.randint(4, 15), random.randint(3, 14)
        c = random.randint(4, 11)
        prod = (a + b) * c
        d = prod - target
        if d >= 0:
            return f"[({a} + {b}) × {c} − {d}] ÷ {e}", ans
        return f"[({a} + {b}) × {c} + {abs(d)}] ÷ {e}", ans

    if q == 29:
        a = random.randint(25, 85)
        b, c = random.randint(3, 12), random.randint(2, 10)
        d = random.randint(3, 8)
        e = random.randint(4, 13)
        return f"{{{a} − ({b} + {c}) × {d}}} + {e}²", (a - (b + c) * d) + (e ** 2)

    if q == 30:
        e = random.randint(3, 8)
        quot = random.randint(4, 18)
        target = e * quot
        b, c = random.randint(3, 10), random.randint(2, 9)
        d = random.randint(3, 7)
        sub_val = (b + c) * d
        needed_sq = target + sub_val
        start_a = max(6, math.isqrt(needed_sq) + 1)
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

    # ==================== LEVEL 31–40: MASTER+ (STRICTLY HARDER THAN Q30) ====================
    if q == 31:
        root_a = random.randint(8, 22)
        b, c = random.randint(9, 24), random.randint(6, 17)
        d = random.randint(7, 16)
        e = random.randint(15, 65)
        return f"√{root_a ** 2} × {b} + {c}² − {d} × {e}", (root_a * b) + (c ** 2) - (d * e)

    if q == 32:
        e = random.randint(4, 12)
        quot = random.randint(10, 38)
        target = e * quot
        a, b = random.randint(9, 24), random.randint(7, 19)
        c = random.randint(6, 15)
        prod = (a + b) * c
        d = prod - target
        f = random.randint(6, 16)
        if d >= 0:
            return f"[({a} + {b}) × {c} − {d}] ÷ {e} + {f}²", quot + (f ** 2)
        return f"[({a} + {b}) × {c} + {abs(d)}] ÷ {e} + {f}²", quot + (f ** 2)

    if q == 33:
        e = random.randint(4, 11)
        quot = random.randint(8, 30)
        target = e * quot
        a, b = random.randint(12, 28), random.randint(7, 18)
        c, d = random.randint(6, 16), random.randint(5, 14)
        diff = (a * b) + (c * d) - target
        rg = random.randint(5, 18)
        if diff >= 0:
            return f"{{({a} × {b}) + ({c} × {d}) − {diff}}} ÷ {e} − √{rg ** 2}", quot - rg
        return f"{{({a} × {b}) + ({c} × {d}) + {abs(diff)}}} ÷ {e} − √{rg ** 2}", quot - rg

    if q == 34:
        a, b = random.randint(14, 34), random.randint(9, 24)
        c = random.randint(7, 19)
        d = random.randint(8, 19)
        e, f = random.randint(6, 16), random.randint(4, 14)
        return f"[({a} × {b}) mod {c}] + {d}² − ({e} × {f})", ((a * b) % c) + (d ** 2) - (e * f)

    if q == 35:
        a = random.randint(5, 11)
        b = random.randint(7, 19)
        c, d = random.randint(8, 20), random.randint(5, 15)
        re_val = random.randint(6, 18)
        f = random.randint(4, 12)
        return f"({a}³ mod {b}) + ({c} × {d}) − √{re_val ** 2} × {f}", ((a ** 3) % b) + (c * d) - (re_val * f)

    if q == 36:
        e = random.randint(4, 11)
        quot = random.randint(8, 28)
        target = e * quot
        b, c = random.randint(6, 16), random.randint(4, 14)
        d = random.randint(4, 11)
        sub_val = (b + c) * d
        needed_sq = target + sub_val
        start_a = max(10, math.isqrt(needed_sq) + 1)
        a = start_a
        for cand_a in range(start_a, start_a + 22):
            rem = (cand_a ** 2) - sub_val
            if rem > 0 and rem % e == 0:
                a = cand_a
                break
        else:
            a = random.randint(12, 20)
            rem_mod = (a ** 2) % e
            sub_val = rem_mod if rem_mod > 0 else e
            b = max(1, sub_val - 1)
            c = sub_val - b
            d = 1
        rf = random.randint(6, 19)
        g, h = random.randint(5, 15), random.randint(4, 12)
        ans = (((a ** 2) - ((b + c) * d)) // e) + rf - (g * h)
        return f"[{a}² − ({b} + {c}) × {d}] ÷ {e} + √{rf ** 2} − ({g} × {h})", ans

    if q == 37:
        d = random.randint(4, 12)
        quot = random.randint(9, 32)
        target = d * quot
        a, b = random.randint(7, 16), random.randint(4, 13)
        sq = (a + b) ** 2
        c = sq - target
        e = random.randint(35, 120)
        f = random.randint(6, 17)
        g = random.randint(5, 15)
        if c >= 0:
            return f"{{({a} + {b})² − {c}}} ÷ {d} + ({e} mod {f}) + {g}²", quot + (e % f) + (g ** 2)
        return f"{{({a} + {b})² + {abs(c)}}} ÷ {d} + ({e} mod {f}) + {g}²", quot + (e % f) + (g ** 2)

    if q == 38:
        a, b = random.randint(14, 32), random.randint(9, 22)
        c = random.randint(8, 20)
        rd = random.randint(7, 19)
        e, f = random.randint(5, 14), random.randint(4, 12)
        return f"[({a} × {b}) − {c}²] + √{rd ** 2} × ({e} + {f})", ((a * b) - (c ** 2)) + (rd * (e + f))

    if q == 39:
        c = random.randint(4, 12)
        quot = random.randint(8, 28)
        target = c * quot
        a = random.randint(5, 10)
        b = target - (a ** 3)
        d, e = random.randint(9, 22), random.randint(6, 17)
        rf = random.randint(6, 18)
        g = random.randint(4, 13)
        if b >= 0:
            return f"({a}³ + {b}) ÷ {c} + ({d}² mod {e}) − √{rf ** 2} + {g}²", quot + ((d ** 2) % e) - rf + (g ** 2)
        return f"({a}³ − {abs(b)}) ÷ {c} + ({d}² mod {e}) − √{rf ** 2} + {g}²", quot + ((d ** 2) % e) - rf + (g ** 2)

    if q == 40:
        ra, rb = random.randint(6, 19), random.randint(6, 19)
        c, d = random.randint(7, 18), random.randint(5, 15)
        e, f = random.randint(8, 22), random.randint(5, 15)
        return f"(√{ra ** 2} × √{rb ** 2}) + {c}² − ({d} × {e}) + ({f}³ mod 9)", (ra * rb) + (c ** 2) - (d * e) + ((f ** 3) % 9)

    # ==================== LEVEL 41–50: GRANDMASTER / GODSPEED ====================
    if q == 41:
        a = 2 * random.randint(14, 48)
        b = 2 * random.randint(10, 34)
        c, d = random.randint(8, 22), random.randint(5, 15)
        e = random.randint(6, 17)
        ans = (a // 2) + ((3 * b) // 2) - (c * d) + (e ** 2)
        return f"0.5 × {a} + 1.5 × {b} − ({c} × {d}) + {e}²", ans

    if q == 42:
        num, den = random.choice([(3, 4), (2, 3), (3, 5), (4, 5), (5, 6), (5, 8)])
        a = den * random.randint(6, 22)
        b, c = random.randint(8, 22), random.randint(5, 16)
        rd = random.randint(6, 18)
        e = random.randint(4, 14)
        ans = ((num * a) // den) + (b * c) - (rd * e)
        return f"({num} ÷ {den}) × {a} + ({b} × {c}) − √{rd ** 2} × {e}", ans

    if q == 43:
        ra = random.randint(5, 16)
        b = random.randint(4, 12)
        c, d = random.randint(8, 22), random.randint(6, 17)
        re_val = random.randint(6, 18)
        f = random.randint(5, 14)
        ans = ((ra + b) ** 2) - (c * d) + (re_val * f)
        return f"(√{ra ** 2} + {b})² − ({c} × {d}) + √{re_val ** 2} × {f}", ans

    if q == 44:
        x = random.randint(7, 32)
        a, b = random.randint(6, 19), random.randint(4, 15)
        c = random.randint(6, 18)
        rhs = ((a + b) * x) - (c ** 2)
        return f"Find ?: ({a} + {b}) × ? − {c}² = {rhs}", x

    if q == 45:
        x = random.randint(5, 26)
        a = random.randint(9, 22)
        b = random.randint(5, 16)
        rc = random.randint(6, 18)
        rhs = (a ** 2) - (x * b) + rc
        return f"Find ?: {a}² − (? × {b}) + √{rc ** 2} = {rhs}", x

    if q == 46:
        a = 2 * random.randint(6, 22)
        b = 2 * random.randint(4, 18)
        e = random.randint(4, 11)
        quot = random.randint(8, 26)
        c = e * random.randint(3, 8)
        d = (e * quot) // c if (e * quot) % c == 0 else None
        if d is None:
            c = e
            d = quot
        f = random.randint(7, 19)
        rg = random.randint(5, 16)
        ans = (5 * (a + b)) // 2 - quot + (f ** 2) - rg
        return f"2.5 × ({a} + {b}) − [({c} × {d}) ÷ {e}] + {f}² − √{rg ** 2}", ans

    if q == 47:
        ra = random.randint(6, 18)
        b = random.randint(5, 15)
        c = random.randint(5, 14)
        d = random.randint(5, 11)
        e = random.randint(7, 19)
        f, g = random.randint(6, 18), random.randint(4, 14)
        return f"{{(√{ra ** 2} + {b}) × {c}}} − ({d}³ mod {e}) + ({f} × {g})", ((ra + b) * c) - ((d ** 3) % e) + (f * g)

    if q == 48:
        num, den = random.choice([(3, 4), (2, 3), (3, 5), (5, 6)])
        a, b = random.randint(5, 14), random.randint(4, 11)
        sq = (a + b) ** 2
        rem = sq % den
        c = rem + den * random.randint(1, 5)
        if c >= sq:
            c = rem
        rd = random.randint(6, 19)
        e, f = random.randint(6, 16), random.randint(5, 14)
        ans = ((num * (sq - c)) // den) + rd - (e * f)
        return f"({num} ÷ {den}) × [({a} + {b})² − {c}] + √{rd ** 2} − ({e} × {f})", ans

    if q == 49:
        a = random.randint(6, 12)
        b, c = random.randint(5, 14), random.randint(4, 12)
        d = random.randint(4, 11)
        e = random.randint(5, 15)
        rf = random.randint(7, 20)
        g, h = random.randint(6, 16), random.randint(5, 13)
        ans = (a ** 3) - ((b + c) * d) + (e ** 2) - rf + (g * h)
        return f"[{a}³ − ({b} + {c}) × {d}] + {e}² − √{rf ** 2} + ({g} × {h})", ans

    # Level 50 (and Overdrive Q51+): Master Boss expression
    scale = max(0, q - 50)
    e = random.randint(4, 11)
    quot = random.randint(10, 32 + scale * 3)
    target = e * quot
    b, c = random.randint(5, 15), random.randint(4, 13)
    d = random.randint(4, 10)
    sub_val = (b + c) * d
    needed_sq = target + sub_val
    start_a = max(10, math.isqrt(needed_sq) + 1)
    for cand_a in range(start_a, start_a + 24):
        rem = (cand_a ** 2) - sub_val
        if rem > 0 and rem % e == 0:
            a = cand_a
            break
    else:
        a = random.randint(12, 22)
        rem_mod = (a ** 2) % e
        sub_val = rem_mod if rem_mod > 0 else e
        b = max(1, sub_val - 1)
        c = sub_val - b
        d = 1

    rf = random.randint(7, 20)
    g = random.randint(5, 11)
    h = random.randint(6, 17)
    j, k = random.randint(6, 16), random.randint(5, 14)
    ans = (((a ** 2) - ((b + c) * d)) // e) + rf + ((g ** 3) % h) + (j * k)
    return f"[{a}² − ({b} + {c}) × {d}] ÷ {e} + √{rf ** 2} + ({g}³ mod {h}) + ({j} × {k})", ans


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
