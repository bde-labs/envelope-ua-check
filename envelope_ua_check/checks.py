from decimal import Decimal
from typing import List, Set, Tuple

from .calc import ONE, P2, P3, ZERO, children, double_count, fmt, is_wood, opening_area, plain, proposed_u, q3, raw_totals, weighted_sum, wood_u
from .model import OPAQUE, Case, Component, Finding, InputError



def check_areas(case: Case) -> Tuple[List[Finding], Set[str]]:
    out: List[Finding] = []
    explained: Set[str] = set()
    for c in case.comps:
        if c.type not in OPAQUE or c.gross_area is None:
            continue
        opens = sum((opening_area(k) for k in children(case, c)), ZERO)
        net = c.gross_area - opens
        if net < 0:
            out.append(Finding(c.id, "areas", "error", "openings " + plain(opens) + " ft2 exceed the gross area " + plain(c.gross_area) + " ft2"))
        elif c.stated_net_area is not None and abs(c.stated_net_area - net) > P2:
            out.append(Finding(c.id, "areas", "error", "stated net area " + plain(c.stated_net_area) + " ft2 differs from gross " + plain(c.gross_area) + " minus openings " + plain(opens) + " = " + plain(net) + " ft2"))
    if any(f.severity == "error" for f in out):
        return out, explained
    code, prop = raw_totals(case)
    for key, which, base in (("code_total", "code", code), ("proposed_total", "proposed", prop)):
        stated = getattr(case.stated, key)
        if stated is None or abs(stated - base) <= P2:
            continue
        ids = double_count(case, stated, base, which)
        if ids is not None:
            explained.add(key)
            out.append(Finding("total", "areas", "error", "stated " + key + " " + fmt(stated, 2) + " counts openings twice (gross area of " + ", ".join(ids) + " plus its openings); total with net areas is " + fmt(base, 2)))
    return out, explained


def check_assembly(case: Case) -> List[Finding]:
    out: List[Finding] = []
    for c in case.comps:
        a = c.assembly
        if a is None or a.kind != "wood_frame":
            continue
        if not is_wood(c):
            out.append(Finding(c.id, "assembly-u", "info", "continuous-insulation wall not recomputed; using stated U " + fmt(proposed_u(c), 3)))
            continue
        uo = wood_u(c)
        if c.stated_u is None or abs(c.stated_u - uo) <= P3:
            continue
        note = ""
        if q3(c.stated_u) == q3(ONE / a.cavity_r):
            note = "; cavity R inverted"
        out.append(Finding(c.id, "assembly-u", "error", "stated U " + fmt(c.stated_u, 3) + " differs from recomputed " + fmt(uo, 3) + " for " + plain(a.cavity_r) + " cavity R in a " + a.stud + " wall at " + str(a.spacing) + " in. o.c." + note))
    return out


def check_tradeoff(case: Case, explained: Set[str]) -> List[Finding]:
    out: List[Finding] = []
    code, prop = raw_totals(case)
    if case.table.style == "ua" and any(c.type == "slab" for c in case.comps):
        out.append(Finding("total", "tradeoff", "warning", "slab components are ignored under edition_style ua"))
    for key, base in (("code_total", code), ("proposed_total", prop)):
        stated = getattr(case.stated, key)
        if stated is not None and key not in explained and abs(stated - base) > P2:
            out.append(Finding("total", "tradeoff", "error", "stated " + key + " " + fmt(stated, 2) + " differs from recomputed " + fmt(base, 2)))
    ok = prop <= code
    out.append(Finding("total", "tradeoff", "info", "proposed " + fmt(prop, 2) + " against code " + fmt(code, 2) + ": " + ("passes" if ok else "fails")))
    if case.stated.passes is not None and case.stated.passes != ok:
        out.append(Finding("total", "tradeoff", "error", "stated passes " + ("true" if case.stated.passes else "false") + " but proposed " + fmt(prop, 2) + (" is within " if ok else " is above ") + "code " + fmt(code, 2)))
    factor = case.table.backstop
    if factor is not None:
        if code > 0:
            ratio = prop / code
            out.append(Finding("total", "tradeoff", "info", "proposed / code is " + fmt(ratio, 3) + " against the backstop factor " + plain(factor)))
            if prop > factor * code:
                out.append(Finding("total", "tradeoff", "error", "proposed / code " + fmt(ratio, 3) + " is above the backstop factor " + plain(factor)))
        elif prop > factor * code:
            out.append(Finding("total", "tradeoff", "error", "proposed " + fmt(prop, 2) + " exceeds the zero code baseline under backstop factor " + plain(factor)))
    return out


def glazed(c: Component) -> bool:
    return c.type in ("window", "skylight") or (c.type == "door" and c.glass_fraction > Decimal("0.5"))


def check_fenestration(case: Case) -> List[Finding]:
    out: List[Finding] = []
    t = case.table
    s = case.stated
    shgc_parts: List[Tuple[Decimal, Decimal]] = []
    need_shgc = t.shgc_cap is not None or s.shgc is not None
    for c in case.comps:
        if glazed(c):
            if c.shgc is None:
                if need_shgc:
                    raise InputError("component " + c.id + " needs shgc")
            else:
                shgc_parts.append((opening_area(c), c.shgc))
    shgc_result = weighted_sum(shgc_parts)
    if shgc_result is not None:
        total, area = shgc_result
        avg = total / area
        if t.shgc_cap is not None and total > t.shgc_cap * area:
            out.append(Finding("total", "fenestration", "error", "area-weighted SHGC " + fmt(avg, 3) + " is above the cap " + plain(t.shgc_cap)))
        if s.shgc is not None and abs(s.shgc * area - total) > P3 * area:
            out.append(Finding("total", "fenestration", "error", "stated area-weighted SHGC " + plain(s.shgc) + " differs from recomputed " + fmt(avg, 3)))
    vertical = [(opening_area(c), proposed_u(c)) for c in case.comps if glazed(c) and c.type != "skylight"]
    v_result = weighted_sum(vertical)
    if v_result is not None:
        total, area = v_result
        vavg = total / area
        if t.max_u is not None and total > t.max_u * area:
            out.append(Finding("total", "fenestration", "error", "area-weighted vertical fenestration U " + fmt(vavg, 3) + " is above the maximum " + plain(t.max_u)))
        if s.u is not None and abs(s.u * area - total) > P3 * area:
            out.append(Finding("total", "fenestration", "error", "stated area-weighted U " + plain(s.u) + " differs from recomputed " + fmt(vavg, 3)))
    sky_result = weighted_sum([(opening_area(c), proposed_u(c)) for c in case.comps if c.type == "skylight"])
    if sky_result is not None:
        total, area = sky_result
        sky = total / area
        if t.max_sky_u is not None and total > t.max_sky_u * area:
            out.append(Finding("total", "fenestration", "error", "area-weighted skylight U " + fmt(sky, 3) + " is above the maximum " + plain(t.max_sky_u)))
    return out


def audit_case(case: Case) -> List[Finding]:
    areas, explained = check_areas(case)
    if any(f.severity == "error" and f.where != "total" for f in areas):
        return areas
    return areas + check_assembly(case) + check_tradeoff(case, explained) + check_fenestration(case)
