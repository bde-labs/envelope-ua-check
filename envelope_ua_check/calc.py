from decimal import ROUND_HALF_UP, Decimal
from typing import Dict, List, Optional, Tuple

from .model import OPAQUE, OPENINGS, Case, Component

P3 = Decimal("0.001")
P2 = Decimal("0.01")
ZERO = Decimal(0)
ONE = Decimal(1)
BASE_R = Decimal("1.97") + Decimal("0.83")


def q3(value: Decimal) -> Decimal:
    return value.quantize(P3, rounding=ROUND_HALF_UP)


def q2(value: Decimal) -> Decimal:
    return value.quantize(P2, rounding=ROUND_HALF_UP)


def fmt(value: Decimal, places: int) -> str:
    return format(value.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP), "f")


def plain(value: Decimal) -> str:
    return format(value.normalize(), "f")


def wood_u(comp: Component) -> Decimal:
    a = comp.assembly
    assert a is not None
    f = Decimal("0.25") if a.spacing == 16 else Decimal("0.22")
    rw = Decimal("4.38") if a.stud == "2x4" else Decimal("6.88")
    ri = a.cavity_r + (Decimal("0.9") if a.cavity_r < 11 else ZERO)
    return q3(f / (BASE_R + rw) + (ONE - f) / (BASE_R + ri))


def is_wood(comp: Component) -> bool:
    a = comp.assembly
    return a is not None and a.kind == "wood_frame" and a.ci_r == 0


def proposed_u(comp: Component) -> Decimal:
    if is_wood(comp):
        return wood_u(comp)
    assert comp.stated_u is not None
    return comp.stated_u


def opening_area(comp: Component) -> Decimal:
    assert comp.unit_area is not None
    return comp.unit_area


def children(case: Case, parent: Component) -> List[Component]:
    return [c for c in case.comps if c.type in OPENINGS and c.parent == parent.id]


def net_area(case: Case, comp: Component) -> Decimal:
    assert comp.gross_area is not None
    net = comp.gross_area - sum((opening_area(c) for c in children(case, comp)), ZERO)
    return net if net > 0 else ZERO


def area_of(case: Case, comp: Component) -> Decimal:
    if comp.type in OPAQUE:
        return net_area(case, comp)
    return opening_area(comp)


def raw_totals(case: Case) -> Tuple[Decimal, Decimal]:
    code = ZERO
    prop = ZERO
    for c in case.comps:
        if c.type == "slab":
            if case.table.style == "tc":
                assert c.perimeter is not None and c.stated_f is not None and case.table.f_slab is not None
                code += case.table.f_slab * c.perimeter
                prop += c.stated_f * c.perimeter
            continue
        area = area_of(case, c)
        code += case.table.u[c.type] * area
        prop += proposed_u(c) * area
    return code, prop


def totals(case: Case) -> Tuple[Decimal, Decimal]:
    code, prop = raw_totals(case)
    return q2(code), q2(prop)


def double_count(case: Case, stated: Decimal, base: Decimal, which: str) -> Optional[List[str]]:
    """Find parents whose openings were counted twice in a stated total."""
    items: List[Tuple[str, Decimal]] = []
    for p in case.comps:
        if p.type not in OPAQUE:
            continue
        opens = sum((opening_area(c) for c in children(case, p)), ZERO)
        if opens == 0:
            continue
        u = case.table.u[p.type] if which == "code" else proposed_u(p)
        items.append((p.id, u * opens))
    diff = stated - base
    n = len(items)
    masks = range(1, 2 ** n) if n <= 12 else [2 ** n - 1]
    for mask in masks:
        total = sum((items[i][1] for i in range(n) if mask >> i & 1), ZERO)
        if abs(diff - total) <= P2:
            return [items[i][0] for i in range(n) if mask >> i & 1]
    return None


def weighted_sum(parts: List[Tuple[Decimal, Decimal]]) -> Optional[Tuple[Decimal, Decimal]]:
    area = sum((a for a, _ in parts), ZERO)
    if area == 0:
        return None
    return sum((a * v for a, v in parts), ZERO), area


def weighted(parts: List[Tuple[Decimal, Decimal]]) -> Optional[Decimal]:
    result = weighted_sum(parts)
    if result is None:
        return None
    total, area = result
    return total / area
