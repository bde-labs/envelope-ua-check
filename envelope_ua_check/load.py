import json
from decimal import Decimal
from typing import Any, Dict, List, Optional

from .model import (
    OPAQUE,
    OPENINGS,
    TYPES,
    U_KEYS,
    Assembly,
    Case,
    CodeTable,
    Component,
    InputError,
    Stated,
)

ZERO = Decimal(0)


def reject_constant(name: str) -> Any:
    raise InputError("JSON constant " + name + " is not allowed")


def obj(value: Any, what: str) -> Dict[str, Any]:
    if not isinstance(value, dict):
        raise InputError(what + " must be an object")
    return value


def num(value: Any, what: str) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, Decimal):
        raise InputError(what + " must be a number")
    if not value.is_finite():
        raise InputError(what + " must be finite")
    if value != 0 and (value.adjusted() > 8 or value.adjusted() < -9):
        raise InputError(what + " is out of range")
    return value


def nonneg(value: Any, what: str) -> Decimal:
    d = num(value, what)
    if d < 0:
        raise InputError(what + " must not be negative")
    return d


def opt(data: Dict[str, Any], key: str, what: str, negative_ok: bool = False) -> Optional[Decimal]:
    if data.get(key) is None:
        return None
    if negative_ok:
        return num(data[key], what + "." + key)
    return nonneg(data[key], what + "." + key)


def text(value: Any, what: str) -> str:
    if not isinstance(value, str) or value == "":
        raise InputError(what + " must be a non-empty string")
    return value


def parse_assembly(raw: Any, what: str) -> Assembly:
    data = obj(raw, what)
    kind = data.get("kind")
    if kind == "declared":
        return Assembly("declared", 0, "", ZERO, ZERO)
    if kind != "wood_frame":
        raise InputError(what + ".kind must be wood_frame or declared")
    spacing = data.get("spacing")
    if isinstance(spacing, bool) or not isinstance(spacing, Decimal) or spacing not in (16, 24):
        raise InputError(what + ".spacing must be 16 or 24")
    stud = data.get("stud")
    if stud not in ("2x4", "2x6"):
        raise InputError(what + ".stud must be 2x4 or 2x6")
    cavity = nonneg(data.get("cavity_r"), what + ".cavity_r")
    if cavity == 0:
        raise InputError(what + ".cavity_r must be above zero")
    ci = ZERO if data.get("ci_r") is None else nonneg(data["ci_r"], what + ".ci_r")
    return Assembly("wood_frame", int(spacing), stud, cavity, ci)


def parse_component(raw: Any, index: int) -> Component:
    what = "components[" + str(index) + "]"
    data = obj(raw, what)
    cid = text(data.get("id"), what + ".id")
    what = "component " + cid
    ctype = data.get("type")
    if ctype not in TYPES:
        raise InputError(what + " has unknown type " + repr(ctype)[:40])
    gross = opt(data, "gross_area", what)
    unit = opt(data, "unit_area", what)
    perim = opt(data, "perimeter", what)
    if ctype in OPAQUE and gross is None:
        raise InputError(what + " needs gross_area")
    if ctype in OPENINGS:
        if unit is None:
            raise InputError(what + " needs unit_area")
    if ctype == "slab" and perim is None:
        raise InputError(what + " needs perimeter")
    parent = ""
    if ctype in OPENINGS:
        parent = text(data.get("parent"), what + ".parent")
    assembly = None
    if data.get("assembly") is not None:
        assembly = parse_assembly(data["assembly"], what + ".assembly")
        if ctype != "wall" and assembly.kind == "wood_frame":
            raise InputError(what + " has a wood_frame assembly but is not a wall")
    stated_u = opt(data, "stated_u", what)
    wood = assembly is not None and assembly.kind == "wood_frame" and assembly.ci_r == 0
    if ctype != "slab" and stated_u is None and not wood:
        raise InputError(what + " needs stated_u")
    glass = ZERO if data.get("glass_fraction") is None else nonneg(data["glass_fraction"], what + ".glass_fraction")
    if glass > 1:
        raise InputError(what + ".glass_fraction must be at most 1")
    return Component(
        cid,
        str(ctype),
        gross,
        unit,
        perim,
        parent,
        opt(data, "stated_net_area", what),
        assembly,
        stated_u,
        opt(data, "stated_f", what),
        opt(data, "shgc", what),
        glass,
    )


def parse_table(raw: Any) -> CodeTable:
    data = obj(raw, "code_table")
    name = text(data.get("name"), "code_table.name")
    style = data.get("edition_style")
    if style not in ("ua", "tc"):
        raise InputError("code_table.edition_style must be ua or tc")
    zone = text(data.get("climate_zone"), "code_table.climate_zone")
    udata = obj(data.get("u"), "code_table.u")
    u = {k: nonneg(udata.get(k), "code_table.u." + k) for k in U_KEYS}
    f_slab = opt(data, "f_slab", "code_table")
    if style == "tc" and f_slab is None:
        raise InputError("code_table.f_slab is required when edition_style is tc")
    return CodeTable(
        name,
        str(style),
        zone,
        u,
        f_slab,
        opt(data, "shgc_cap", "code_table"),
        opt(data, "max_area_weighted_u", "code_table"),
        opt(data, "max_skylight_u", "code_table"),
        opt(data, "backstop_factor", "code_table"),
    )


def parse_case(raw: Any, label: str) -> Case:
    data = obj(raw, "case")
    if "code_table" not in data:
        raise InputError("missing code_table")
    table = parse_table(data["code_table"])
    house = obj(data.get("house"), "house")
    items = house.get("components")
    if not isinstance(items, list) or not items:
        raise InputError("house.components must be a non-empty list")
    comps = [parse_component(c, i) for i, c in enumerate(items)]
    by_id: Dict[str, Component] = {}
    for c in comps:
        if c.id in by_id:
            raise InputError("duplicate component id " + c.id)
        by_id[c.id] = c
    for c in comps:
        if c.type in OPENINGS:
            p = by_id.get(c.parent)
            if p is None or p.type not in OPAQUE:
                raise InputError("opening " + c.id + " has no valid parent")
    if table.style == "tc":
        for c in comps:
            if c.type == "slab" and c.stated_f is None:
                raise InputError("slab " + c.id + " needs stated_f under edition_style tc")
    sd = obj(house.get("stated", {}), "house.stated")
    passes = sd.get("passes")
    if passes is not None and not isinstance(passes, bool):
        raise InputError("house.stated.passes must be true or false")
    stated = Stated(
        opt(sd, "proposed_total", "house.stated"),
        opt(sd, "code_total", "house.stated"),
        passes,
        opt(sd, "area_weighted_shgc", "house.stated"),
        opt(sd, "area_weighted_u", "house.stated"),
    )
    return Case(label, table, comps, stated)


def load_cases(raw_text: str) -> List[Case]:
    try:
        data = json.loads(raw_text, parse_float=Decimal, parse_int=Decimal, parse_constant=reject_constant)
    except json.JSONDecodeError:
        raise InputError("invalid JSON")
    except RecursionError:
        raise InputError("JSON is nested too deeply")
    if isinstance(data, dict):
        label = data["case"] if isinstance(data.get("case"), str) and data["case"] != "" else ""
        return [parse_case(data, label)]
    if isinstance(data, list) and data:
        cases: List[Case] = []
        for i, item in enumerate(data):
            label = "case-" + str(i + 1)
            if isinstance(item, dict) and isinstance(item.get("case"), str) and item["case"] != "":
                label = item["case"]
            cases.append(parse_case(item, label))
        return cases
    raise InputError("top level must be an object or a non-empty list of objects")


def read_text(data: bytes, limit: int) -> str:
    if len(data) > limit:
        raise InputError("larger than " + str(limit) + " bytes")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        raise InputError("not valid UTF-8")


__all__ = ["load_cases", "read_text"]
