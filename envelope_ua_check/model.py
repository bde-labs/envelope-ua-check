from dataclasses import dataclass
from decimal import Decimal
from typing import Dict, List, Optional

NL = chr(10)
MAX_BYTES = 1000000
CHECKS = ("areas", "assembly-u", "tradeoff", "fenestration")
OPAQUE = ("ceiling", "wall", "floor", "basement_wall")
OPENINGS = ("window", "skylight", "door")
TYPES = OPAQUE + OPENINGS + ("slab",)
U_KEYS = ("ceiling", "wall", "window", "skylight", "door", "floor", "basement_wall")


class InputError(Exception):
    pass


@dataclass
class Assembly:
    kind: str
    spacing: int
    stud: str
    cavity_r: Decimal
    ci_r: Decimal


@dataclass
class Component:
    id: str
    type: str
    gross_area: Optional[Decimal]
    unit_area: Optional[Decimal]
    perimeter: Optional[Decimal]
    parent: str
    stated_net_area: Optional[Decimal]
    assembly: Optional[Assembly]
    stated_u: Optional[Decimal]
    stated_f: Optional[Decimal]
    shgc: Optional[Decimal]
    glass_fraction: Decimal


@dataclass
class CodeTable:
    name: str
    style: str
    zone: str
    u: Dict[str, Decimal]
    f_slab: Optional[Decimal]
    shgc_cap: Optional[Decimal]
    max_u: Optional[Decimal]
    max_sky_u: Optional[Decimal]
    backstop: Optional[Decimal]


@dataclass
class Stated:
    proposed_total: Optional[Decimal]
    code_total: Optional[Decimal]
    passes: Optional[bool]
    shgc: Optional[Decimal]
    u: Optional[Decimal]


@dataclass
class Case:
    label: str
    table: CodeTable
    comps: List[Component]
    stated: Stated


@dataclass
class Finding:
    where: str
    check: str
    severity: str
    message: str
