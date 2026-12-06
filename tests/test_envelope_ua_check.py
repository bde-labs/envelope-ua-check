import contextlib
import copy
import io
import json
import os
import unittest
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple

from envelope_ua_check import calc, cli
from envelope_ua_check.checks import audit_case
from envelope_ua_check.load import load_cases
from envelope_ua_check.model import Case, Finding, InputError

HERE = os.path.dirname(os.path.abspath(__file__))
SAMPLES = os.path.join(os.path.dirname(HERE), "samples")

TABLE: Dict[str, Any] = {
    "name": "EXAMPLE-CODE",
    "edition_style": "ua",
    "climate_zone": "EX-5",
    "u": {"ceiling": 0.026, "wall": 0.06, "window": 0.3, "skylight": 0.55, "door": 0.3, "floor": 0.05, "basement_wall": 0.05},
    "f_slab": 0.54,
    "shgc_cap": None,
    "max_area_weighted_u": None,
    "max_skylight_u": None,
    "backstop_factor": None,
}


def wall(cavity: int, stud: str = "2x6", stated_u: Optional[float] = None, spacing: int = 16) -> Dict[str, Any]:
    w: Dict[str, Any] = {"id": "wall-1", "type": "wall", "gross_area": 2400}
    w["assembly"] = {"kind": "wood_frame", "spacing": spacing, "stud": stud, "cavity_r": cavity}
    if stated_u is not None:
        w["stated_u"] = stated_u
    return w


def comps(w: Dict[str, Any], windows: Optional[List[Dict[str, Any]]] = None) -> List[Dict[str, Any]]:
    out = [
        {"id": "ceiling-1", "type": "ceiling", "gross_area": 1500, "stated_u": 0.026},
        {"id": "skylight-1", "type": "skylight", "unit_area": 20, "parent": "ceiling-1", "stated_u": 0.5, "shgc": 0.25},
        w,
        {"id": "door-1", "type": "door", "unit_area": 40, "parent": "wall-1", "stated_u": 0.2, "glass_fraction": 0},
    ]
    out += windows or [{"id": "win-1", "type": "window", "unit_area": 360, "parent": "wall-1", "stated_u": 0.27, "shgc": 0.25}]
    return out


def make(w: Dict[str, Any], stated: Optional[Dict[str, Any]] = None, table: Optional[Dict[str, Any]] = None, windows: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    t = copy.deepcopy(TABLE)
    t.update(table or {})
    house: Dict[str, Any] = {"components": comps(w, windows)}
    if stated is not None:
        house["stated"] = stated
    return {"code_table": t, "house": house}


def load(data: Any) -> List[Case]:
    return load_cases(json.dumps(data))


def audit(data: Any) -> List[Finding]:
    return [f for c in load(data) for f in audit_case(c)]


def errors(data: Any, check: Optional[str] = None) -> List[str]:
    return [f.message for f in audit(data) if f.severity == "error" and (check is None or f.check == check)]


def infos(data: Any) -> List[str]:
    return [f.message for f in audit(data) if f.severity == "info"]


def two_windows(a1: int, u1: float, a2: int, u2: float, s1: float = 0.25, s2: float = 0.4) -> List[Dict[str, Any]]:
    return [
        {"id": "win-1", "type": "window", "unit_area": a1, "parent": "wall-1", "stated_u": u1, "shgc": s1},
        {"id": "win-2", "type": "window", "unit_area": a2, "parent": "wall-1", "stated_u": u2, "shgc": s2},
    ]


def run(args: List[str], files: Dict[str, bytes]) -> Tuple[int, str, str]:
    def reader(path: str) -> bytes:
        if path in files:
            return files[path]
        raise OSError("missing")

    out = io.StringIO()
    err = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main(args, reader)
    return code, out.getvalue(), err.getvalue()


def sample(name: str) -> bytes:
    with open(os.path.join(SAMPLES, name), "rb") as fh:
        return fh.read()


class AssemblyTests(unittest.TestCase):
    def u(self, cavity: int, stud: str, spacing: int = 16) -> str:
        case = load(make(wall(cavity, stud, None, spacing)))[0]
        wall_comp = [c for c in case.comps if c.id == "wall-1"][0]
        return str(calc.wood_u(wall_comp))

    def test_table_3_13_values(self) -> None:
        self.assertEqual(self.u(11, "2x4"), "0.089")
        self.assertEqual(self.u(13, "2x4"), "0.082")
        self.assertEqual(self.u(19, "2x6"), "0.060")
        self.assertEqual(self.u(21, "2x6"), "0.057")

    def test_24_inch_spacing_and_low_cavity_r(self) -> None:
        self.assertEqual(self.u(13, "2x4", 24), "0.080")
        self.assertEqual(self.u(7, "2x4"), "0.105")

    def test_inverted_cavity_r_is_an_error(self) -> None:
        found = errors(make(wall(13, "2x4", 0.077)), "assembly-u")
        self.assertEqual(len(found), 1)
        self.assertIn("cavity R inverted", found[0])
        self.assertIn("recomputed 0.082", found[0])

    def test_stated_u_within_tolerance_passes(self) -> None:
        self.assertEqual(errors(make(wall(13, "2x4", 0.083)), "assembly-u"), [])
        self.assertEqual(errors(make(wall(13, "2x4", 0.082)), "assembly-u"), [])

    def test_continuous_insulation_wall_is_not_recomputed(self) -> None:
        w = wall(19, "2x6", 0.055)
        w["assembly"]["ci_r"] = 4
        data = make(w)
        self.assertEqual(errors(data, "assembly-u"), [])
        self.assertTrue(any("not recomputed" in m and "0.055" in m for m in infos(data)))


class AreaTests(unittest.TestCase):
    def test_ceiling_net_area(self) -> None:
        case = load(make(wall(21)))[0]
        self.assertEqual(calc.net_area(case, case.comps[0]), Decimal(1480))

    def test_wall_net_area(self) -> None:
        case = load(make(wall(21)))[0]
        self.assertEqual(calc.net_area(case, case.comps[2]), Decimal(2000))

    def test_stated_net_area_mismatch_is_an_error(self) -> None:
        w = wall(21)
        w["stated_net_area"] = 2400
        found = errors(make(w), "areas")
        self.assertEqual(len(found), 1)
        self.assertIn("= 2000 ft2", found[0])
        w["stated_net_area"] = 2000
        self.assertEqual(errors(make(w), "areas"), [])

    def test_openings_larger_than_the_wall_are_an_error(self) -> None:
        windows = [{"id": "win-1", "type": "window", "unit_area": 2460, "parent": "wall-1", "stated_u": 0.27, "shgc": 0.25}]
        found = errors(make(wall(21), None, None, windows), "areas")
        self.assertEqual(len(found), 1)
        self.assertIn("exceed the gross area 2400", found[0])

    def test_code_total_with_walls_not_netted_is_a_double_count(self) -> None:
        found = errors(make(wall(21), {"code_total": 313.48}), "areas")
        self.assertEqual(len(found), 1)
        self.assertIn("313.48", found[0])
        self.assertIn("289.48", found[0])
        self.assertIn("wall-1", found[0])

    def test_all_gross_areas_are_also_a_double_count(self) -> None:
        found = errors(make(wall(21), {"code_total": 314.0}), "areas")
        self.assertEqual(len(found), 1)
        self.assertIn("ceiling-1, wall-1", found[0])

    def test_double_count_in_the_proposed_total(self) -> None:
        found = errors(make(wall(21), {"proposed_total": 267.68 + 0.057 * 400}), "areas")
        self.assertEqual(len(found), 1)
        self.assertIn("proposed_total", found[0])
        self.assertEqual(errors(make(wall(21), {"proposed_total": 267.68 + 0.057 * 400}), "tradeoff"), [])


class TradeoffTests(unittest.TestCase):
    TABLE_CODES = {"code_total": 289.48}

    def totals(self, data: Any) -> Tuple[str, str]:
        code, prop = calc.totals(load(data)[0])
        return str(code), str(prop)

    def r13(self, stated: Optional[Dict[str, Any]] = None, table: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        return make(wall(13, "2x4", 0.082), stated, table, [{"id": "win-1", "type": "window", "unit_area": 360, "parent": "wall-1", "stated_u": 0.27, "shgc": 0.25}])

    def test_code_ua(self) -> None:
        self.assertEqual(self.totals(make(wall(21)))[0], "289.48")

    def test_r13_house_fails_the_trade_off(self) -> None:
        data = self.r13({"passes": False})
        self.assertEqual(self.totals(data)[1], "317.68")
        self.assertEqual(errors(data), [])
        self.assertTrue(any("fails" in m for m in infos(data)))

    def test_stated_pass_on_a_failing_house_is_an_error(self) -> None:
        found = errors(self.r13({"passes": True}), "tradeoff")
        self.assertEqual(len(found), 1)
        self.assertIn("317.68 is above code 289.48", found[0])

    def test_r21_house_passes(self) -> None:
        data = make(wall(21), {"passes": True})
        self.assertEqual(self.totals(data)[1], "267.68")
        self.assertEqual(errors(data), [])

    def test_backstop_factor_inside_is_info_only(self) -> None:
        data = self.r13({"passes": False}, {"backstop_factor": 1.15})
        self.assertEqual(errors(data), [])
        self.assertTrue(any("1.097 against the backstop factor 1.15" in m for m in infos(data)))

    def test_backstop_factor_breach_is_an_error(self) -> None:
        found = errors(self.r13({"passes": False}, {"backstop_factor": 1.05}), "tradeoff")
        self.assertEqual(len(found), 1)
        self.assertIn("1.097 is above the backstop factor 1.05", found[0])

    def tc(self, cavity: int) -> Dict[str, Any]:
        stud = "2x6" if cavity == 21 else "2x4"
        data = make(wall(cavity, stud), None, {"edition_style": "tc", "f_slab": 0.54})
        data["house"]["components"].append({"id": "slab-1", "type": "slab", "perimeter": 160, "stated_f": 0.52})
        return data

    def test_tc_code_total(self) -> None:
        self.assertEqual(self.totals(self.tc(21))[0], "375.88")

    def test_tc_r21_house_passes(self) -> None:
        self.assertEqual(self.totals(self.tc(21))[1], "350.88")
        self.assertTrue(any("passes" in m for m in infos(self.tc(21))))

    def test_tc_r13_house_fails(self) -> None:
        self.assertEqual(self.totals(self.tc(13))[1], "400.88")
        self.assertTrue(any("fails" in m for m in infos(self.tc(13))))

    def test_ua_style_ignores_the_slab_with_a_warning(self) -> None:
        data = self.tc(21)
        data["code_table"]["edition_style"] = "ua"
        self.assertEqual(self.totals(data), ("289.48", "267.68"))
        self.assertEqual([f.severity for f in audit(data) if f.severity == "warning"], ["warning"])

    def test_stated_total_mismatch_is_an_error(self) -> None:
        found = errors(make(wall(21), {"proposed_total": 270.0}), "tradeoff")
        self.assertEqual(len(found), 1)
        self.assertIn("270.00 differs from recomputed 267.68", found[0])
        self.assertEqual(errors(make(wall(21), {"proposed_total": 267.685, "code_total": 289.47})), [])

    def test_declared_u_preserves_precision_in_tradeoff_totals(self) -> None:
        data = {
            "code_table": copy.deepcopy(TABLE),
            "house": {
                "components": [
                    {"id": "wall-1", "type": "wall", "gross_area": 1000, "stated_u": 0.0604, "assembly": {"kind": "declared"}},
                ],
                "stated": {"code_total": 60.00, "proposed_total": 60.40, "passes": False},
            },
        }
        self.assertEqual(self.totals(data), ("60.00", "60.40"))
        self.assertEqual(errors(data), [])
        self.assertTrue(any("proposed 60.40 against code 60.00: fails" in m for m in infos(data)))
        data["house"]["stated"]["passes"] = True
        self.assertEqual(len(errors(data, "tradeoff")), 1)

    def test_sub_cent_tradeoff_and_backstop_use_unrounded_totals(self) -> None:
        data = {
            "code_table": copy.deepcopy(TABLE),
            "house": {
                "components": [
                    {"id": "wall-1", "type": "wall", "gross_area": 100, "stated_u": 0.06004, "assembly": {"kind": "declared"}},
                ],
                "stated": {"code_total": 6.00, "proposed_total": 6.00, "passes": False},
            },
        }
        self.assertEqual(errors(data), [])
        self.assertTrue(any("proposed 6.00 against code 6.00: fails" in m for m in infos(data)))
        data["house"]["stated"]["passes"] = True
        self.assertEqual(len(errors(data, "tradeoff")), 1)
        data["house"]["stated"]["passes"] = False
        data["code_table"]["backstop_factor"] = 1.0
        found = errors(data, "tradeoff")
        self.assertEqual(len(found), 1)
        self.assertIn("is above the backstop factor 1", found[0])

    def test_backstop_enforced_when_code_total_is_zero(self) -> None:
        table = copy.deepcopy(TABLE)
        table["u"]["wall"] = 0
        table["backstop_factor"] = 1.15
        data = {
            "code_table": table,
            "house": {
                "components": [
                    {"id": "wall-1", "type": "wall", "gross_area": 100, "stated_u": 0.06, "assembly": {"kind": "declared"}},
                ],
                "stated": {"passes": False},
            },
        }
        found = errors(data, "tradeoff")
        self.assertEqual(len(found), 1)
        self.assertIn("exceeds the zero code baseline under backstop factor 1.15", found[0])
        data["house"]["components"][0]["stated_u"] = 0
        data["house"]["stated"]["passes"] = True
        self.assertEqual(errors(data, "tradeoff"), [])


class FenestrationTests(unittest.TestCase):
    def fen(self, windows: List[Dict[str, Any]], table: Dict[str, Any], stated: Optional[Dict[str, Any]] = None) -> List[str]:
        data = make(wall(21), stated, table, windows)
        data["house"]["components"] = [c for c in data["house"]["components"] if c["id"] != "skylight-1"]
        return errors(data, "fenestration")

    def test_mixed_shgc_over_the_cap_is_an_error(self) -> None:
        found = self.fen(two_windows(300, 0.27, 60, 0.27), {"shgc_cap": 0.25})
        self.assertEqual(len(found), 1)
        self.assertIn("SHGC 0.275 is above the cap 0.25", found[0])

    def test_uniform_shgc_at_the_cap_passes(self) -> None:
        self.assertEqual(self.fen(two_windows(300, 0.27, 60, 0.27, 0.25, 0.25), {"shgc_cap": 0.25}), [])

    def glass_door(self, fraction: float) -> List[str]:
        windows = two_windows(300, 0.27, 60, 0.27, 0.25, 0.25)
        data = make(wall(21), None, {"shgc_cap": 0.25}, windows)
        data["house"]["components"] = [c for c in data["house"]["components"] if c["id"] != "skylight-1"]
        for c in data["house"]["components"]:
            if c["id"] == "door-1":
                c["glass_fraction"] = fraction
                c["shgc"] = 0.6
        return errors(data, "fenestration")

    def test_door_with_glass_fraction_06_counts_toward_shgc(self) -> None:
        self.assertEqual(len(self.glass_door(0.6)), 1)

    def test_door_with_glass_fraction_04_does_not_count(self) -> None:
        self.assertEqual(self.glass_door(0.4), [])
        self.assertEqual(self.glass_door(0.5), [])

    def test_vertical_u_below_the_maximum_passes(self) -> None:
        self.assertEqual(self.fen(two_windows(300, 0.27, 60, 0.32), {"max_area_weighted_u": 0.3}), [])

    def test_vertical_u_above_the_maximum_is_an_error(self) -> None:
        found = self.fen(two_windows(300, 0.27, 60, 0.48), {"max_area_weighted_u": 0.3})
        self.assertEqual(len(found), 1)
        self.assertIn("U 0.305 is above the maximum 0.3", found[0])

    def test_skylight_u_above_the_maximum_is_an_error(self) -> None:
        found = errors(make(wall(21), None, {"max_skylight_u": 0.45}), "fenestration")
        self.assertEqual(len(found), 1)
        self.assertIn("skylight U 0.500", found[0])

    def test_stated_averages_must_match(self) -> None:
        self.assertEqual(len(self.fen(two_windows(300, 0.27, 60, 0.32, 0.25, 0.25), {}, {"area_weighted_shgc": 0.3})), 1)
        self.assertEqual(len(self.fen(two_windows(300, 0.27, 60, 0.32, 0.25, 0.25), {}, {"area_weighted_u": 0.5})), 1)
        self.assertEqual(self.fen(two_windows(300, 0.27, 60, 0.32, 0.25, 0.25), {}, {"area_weighted_shgc": 0.25, "area_weighted_u": 0.278}), [])
        self.assertEqual(self.fen(two_windows(300, 0.27, 60, 0.32, 0.25, 0.25), {}, {"area_weighted_shgc": 0.251}), [])
        self.assertEqual(len(self.fen(two_windows(300, 0.27, 60, 0.32, 0.25, 0.25), {}, {"area_weighted_shgc": 0.252})), 1)

    def test_missing_shgc_with_a_cap_is_invalid_input(self) -> None:
        data = make(wall(21), None, {"shgc_cap": 0.25}, two_windows(300, 0.27, 60, 0.27))
        del data["house"]["components"][4]["shgc"]
        with self.assertRaises(InputError):
            audit(data)

    def test_unrounded_weighted_shgc_slightly_above_cap_fails(self) -> None:
        found = self.fen(two_windows(200, 0.27, 100, 0.27, 0.25, 0.251), {"shgc_cap": 0.25})
        self.assertEqual(len(found), 1)
        self.assertIn("SHGC 0.250 is above the cap 0.25", found[0])
        avg = calc.weighted([(Decimal(200), Decimal("0.250")), (Decimal(100), Decimal("0.251"))])
        self.assertIsNotNone(avg)
        assert avg is not None
        self.assertGreater(avg, Decimal("0.25"))
        self.assertEqual(self.fen(two_windows(200, 0.27, 100, 0.27, 0.20, 0.35), {"shgc_cap": 0.25}), [])

    def test_unrounded_weighted_vertical_and_skylight_u_above_limits_fail(self) -> None:
        vfound = self.fen(two_windows(200, 0.300, 100, 0.301), {"max_area_weighted_u": 0.3})
        self.assertEqual(len(vfound), 1)
        self.assertIn("vertical fenestration U 0.300 is above the maximum 0.3", vfound[0])
        data = make(wall(21), None, {"max_skylight_u": 0.55})
        data["house"]["components"] = [c for c in data["house"]["components"] if c["id"] != "skylight-1"] + [
            {"id": "sky-1", "type": "skylight", "unit_area": 200, "parent": "ceiling-1", "stated_u": 0.55, "shgc": 0.25},
            {"id": "sky-2", "type": "skylight", "unit_area": 100, "parent": "ceiling-1", "stated_u": 0.551, "shgc": 0.25},
        ]
        sfound = errors(data, "fenestration")
        self.assertEqual(len(sfound), 1)
        self.assertIn("skylight U 0.550 is above the maximum 0.55", sfound[0])


class InputTests(unittest.TestCase):
    def exit_code(self, content: bytes) -> int:
        return run(["case.json"], {"case.json": content})[0]

    def valid(self) -> Dict[str, Any]:
        return make(wall(21))

    def test_invalid_json_exits_2(self) -> None:
        code, out, err = run(["case.json"], {"case.json": b"{nope"})
        self.assertEqual((code, out), (2, ""))
        self.assertEqual(err, "error: case.json: invalid JSON" + chr(10))

    def test_missing_code_table_exits_2(self) -> None:
        data = self.valid()
        del data["code_table"]
        self.assertEqual(run(["case.json"], {"case.json": json.dumps(data).encode()})[2], "error: case.json: missing code_table" + chr(10))

    def test_opening_with_unknown_parent_exits_2(self) -> None:
        data = self.valid()
        data["house"]["components"][3]["parent"] = "nowhere"
        self.assertEqual(self.exit_code(json.dumps(data).encode()), 2)
        data["house"]["components"][3]["parent"] = "skylight-1"
        self.assertEqual(self.exit_code(json.dumps(data).encode()), 2)

    def test_unknown_component_type_exits_2(self) -> None:
        data = self.valid()
        data["house"]["components"][0]["type"] = "roof"
        self.assertEqual(self.exit_code(json.dumps(data).encode()), 2)

    def test_negative_area_exits_2(self) -> None:
        data = self.valid()
        data["house"]["components"][0]["gross_area"] = -1
        self.assertEqual(self.exit_code(json.dumps(data).encode()), 2)

    def test_tc_style_without_f_slab_exits_2(self) -> None:
        data = self.valid()
        data["code_table"]["edition_style"] = "tc"
        data["code_table"]["f_slab"] = None
        self.assertEqual(self.exit_code(json.dumps(data).encode()), 2)

    def test_bad_numbers_and_constants_exit_2(self) -> None:
        text = json.dumps(self.valid())
        self.assertEqual(self.exit_code(text.replace("0.026", "NaN", 1).encode()), 2)
        self.assertEqual(self.exit_code(text.replace("0.026", "1e999", 1).encode()), 2)
        self.assertEqual(self.exit_code(text.replace("0.026", "true", 1).encode()), 2)
        self.assertEqual(self.exit_code(("[" * 5000).encode()), 2)

    def test_non_utf8_and_oversize_and_missing_files_exit_2(self) -> None:
        self.assertEqual(run(["case.json"], {"case.json": b"{" + bytes([233]) + b"}"})[2], "error: case.json: not valid UTF-8" + chr(10))
        self.assertEqual(run(["case.json"], {"case.json": b" " * 1000001})[2], "error: case.json: larger than 1000000 bytes" + chr(10))
        self.assertEqual(run(["gone.json"], {})[2], "error: gone.json: cannot read file" + chr(10))

    def test_unknown_option_and_no_files_exit_2(self) -> None:
        usage = "error: expected [--json] FILE..." + chr(10)
        self.assertEqual(run(["--bogus"], {}), (2, "", usage))
        self.assertEqual(run([], {}), (2, "", usage))
        self.assertEqual(run(["--json", "--json", "a.json"], {})[0], 2)

    def test_json_output(self) -> None:
        data = make(wall(21), {"passes": False})
        code, out, err = run(["--json", "case.json"], {"case.json": json.dumps(data).encode()})
        parsed = json.loads(out)
        self.assertEqual((code, err, parsed["errors"], parsed["cases"]), (1, "", 1, 1))
        self.assertEqual(parsed["findings"][-1]["check"], "tradeoff")

    def test_plain_output_lines(self) -> None:
        data = make(wall(21), {"passes": False})
        code, out, err = run(["case.json"], {"case.json": json.dumps(data).encode()})
        lines = out.split(chr(10))
        self.assertEqual(lines[0], "case.json:total tradeoff info: proposed 267.68 against code 289.48: passes")
        self.assertTrue(lines[1].startswith("case.json:total tradeoff error: stated passes false but proposed 267.68 is within code 289.48"))
        self.assertEqual(lines[2], "files: 1, cases: 1, errors: 1, warnings: 0")

    def test_single_object_preserves_explicit_case_label(self) -> None:
        data = make(wall(21), {"passes": False})
        data["case"] = "house-A"
        encoded = json.dumps(data).encode()
        code, out, err = run(["case.json"], {"case.json": encoded})
        self.assertEqual((code, err), (1, ""))
        lines = out.split(chr(10))
        self.assertEqual(lines[0], "case.json:house-A/total tradeoff info: proposed 267.68 against code 289.48: passes")
        self.assertTrue(lines[1].startswith("case.json:house-A/total tradeoff error:"))
        jcode, jout, jerr = run(["--json", "case.json"], {"case.json": encoded})
        self.assertEqual((jcode, jerr), (1, ""))
        self.assertEqual(json.loads(jout)["findings"][0]["where"], "house-A/total")
        data["case"] = ""
        code_empty, out_empty, _ = run(["case.json"], {"case.json": json.dumps(data).encode()})
        self.assertEqual(code_empty, 1)
        self.assertTrue(out_empty.startswith("case.json:total tradeoff info:"))


class SampleTests(unittest.TestCase):
    def test_valid_sample_exits_0(self) -> None:
        code, out, err = run(["valid.json"], {"valid.json": sample("valid.json")})
        self.assertEqual((code, err), (0, ""))
        self.assertIn("errors: 0", out)

    def test_fail_sample_exits_1_with_one_error_per_case(self) -> None:
        code, out, err = run(["--json", "fail.json"], {"fail.json": sample("fail.json")})
        self.assertEqual(code, 1)
        rows = json.loads(out)["findings"]
        counts: Dict[str, int] = {}
        for r in rows:
            if r["severity"] == "error":
                case = r["where"].split("/")[0]
                counts[case] = counts.get(case, 0) + 1
        self.assertEqual(len(counts), 11)
        self.assertEqual(set(counts.values()), {1})


if __name__ == "__main__":
    unittest.main()
