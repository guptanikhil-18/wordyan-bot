"""
handlers/abacus/math_engine.py
------------------------------
Exact 30-Level Progressive Math Engine for Abacus:
- Guaranteed 100% integer answers (never decimal/float)
- Negative answers allowed naturally in mid/high levels
- L1–L5:   Add / Sub
- L6–L10:  Multiply / Exact Divide
- L11–L15: BODMAS without brackets
- L16–L20: Single Brackets
- L21–L25: Powers (²) + Nested Brackets
- L26–L30: Square Roots (√) + Powers + Nested Brackets
"""

import ast
import math
import random
from collections import deque
from typing import Tuple, Optional, Deque

_recent_questions: Deque[str] = deque(maxlen=150)


def verify_exact_integer(expr_str: str) -> Optional[int]:
    """Evaluates expression and guarantees every division is exact with zero remainder."""
    clean = (
        expr_str.replace("×", "*")
        .replace("÷", "/")
        .replace("−", "-")
        .replace("{", "(")
        .replace("}", ")")
        .replace("[", "(")
        .replace("]", ")")
        .replace("²", "**2")
    )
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

        def _eval(n):
            if isinstance(n, ast.Expression):
                return _eval(n.body)
            if isinstance(n, ast.Constant) and isinstance(n.value, int):
                return n.value
            if isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.USub):
                return -_eval(n.operand)
            if isinstance(n, ast.BinOp):
                left = _eval(n.left)
                right = _eval(n.right)
                if isinstance(n.op, ast.Add):
                    return left + right
                if isinstance(n.op, ast.Sub):
                    return left - right
                if isinstance(n.op, ast.Mult):
                    return left * right
                if isinstance(n.op, ast.Pow):
                    return left ** right
                if isinstance(n.op, ast.Div):
                    if right == 0 or left % right != 0:
                        raise ValueError("Decimal division blocked")
                    return left // right
            raise ValueError("Invalid AST")

        res = _eval(node)
        return res if isinstance(res, int) else None
    except Exception:
        return None


def _generate_exact_level(q: int) -> Tuple[str, int]:
    """Generates exact pattern & guaranteed integer answer for level q (1..30+)."""

    # ==================== LEVEL 1–5: ADD / SUB ====================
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

    # ==================== LEVEL 6–10: MULTIPLY / DIVIDE ====================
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

    # ==================== LEVEL 11–15: BINA BRACKET BODMAS ====================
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

    # ==================== LEVEL 16–20: SINGLE BRACKET ====================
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

    # ==================== LEVEL 21–25: POWERS + NESTED BRACKET ====================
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

    # ==================== LEVEL 26–30+: ADVANCED ====================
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

    # 30 (and Q31+ Overdrive): [a² − (b + c) × d] ÷ e + √f (exact integer division)
    scale = max(0, q - 30)
    e = random.randint(3, 8)
    quot = random.randint(4, 18 + scale * 2)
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


def generate_question(level: int) -> Tuple[str, int]:
    q_level = max(1, int(level))

    for _ in range(200):
        raw_expr, ans = _generate_exact_level(q_level)
        verified = verify_exact_integer(raw_expr)
        if verified is None or verified != ans:
            continue
        if q_level <= 15 and ans < 0:
            continue
        if raw_expr in _recent_questions:
            continue
        _recent_questions.append(raw_expr)
        return f"{raw_expr} = ?", ans

    a, b = random.randint(10, 30), random.randint(5, 20)
    return f"{a} + {b} = ?", a + b