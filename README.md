# envelope-ua-check

Recheck made-up house takeoffs against a declared energy-code envelope table.

[![Checks](https://github.com/bde-labs/envelope-ua-check/actions/workflows/checks.yml/badge.svg)](https://github.com/bde-labs/envelope-ua-check/actions/workflows/checks.yml) ![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue) ![Zero Dependencies](https://img.shields.io/badge/dependencies-none-brightgreen) ![MIT License](https://img.shields.io/badge/license-MIT-green)

## Quickstart

Run directly with `uvx` or install with `pipx` (Python 3.9+, zero dependencies):

```sh
# Run without installing on your own files
uvx --from git+https://github.com/bde-labs/envelope-ua-check envelope-ua-check path/to/house.json

# Or install as a CLI command
pipx install git+https://github.com/bde-labs/envelope-ua-check
envelope-ua-check path/to/house.json

# Or clone the repository and run on a bundled sample
git clone https://github.com/bde-labs/envelope-ua-check.git && cd envelope-ua-check
python3 -B -m envelope_ua_check samples/valid.json
```

The bundled sample exits 0:

```
samples/valid.json:total tradeoff info: proposed 267.68 against code 289.48: passes
files: 1, cases: 1, errors: 0, warnings: 0
```

An offline checker for made-up house "takeoffs": the list of wall, ceiling, window, door and skylight areas with their insulation and window ratings. It redoes the energy-code envelope trade-off math (the IECC "Total UA" path, called "Component Performance" with TC in 2024) and reports where the stated numbers do not add up. It only reads files.

This is an engineering demo on made-up data. It is NOT a code-compliance determination and no substitute for REScheck or a code official. It ships no IECC text and no IECC table values (the IECC is copyrighted by the ICC): you must transcribe your own adopted edition and local amendments into the `code_table` of each input. The samples use an invented table named EXAMPLE-CODE.

Out of scope: basement depth effects, steel framing, mass walls, ERI and R405 paths, air leakage.

## Run

```
python3 -B -m envelope_ua_check [--json] FILE...
bash check
```

Each file is JSON: either one object `{"code_table": {...}, "house": {...}}` or a list of such objects, each with an optional `"case"` name that prefixes its findings. Numbers are read as exact decimals.

- `code_table`: `name`, `edition_style` (`ua` or `tc`), `climate_zone`, `u` (ceiling, wall, window, skylight, door, floor, basement_wall), `f_slab` (for `tc`), and optional limits `shgc_cap`, `max_area_weighted_u`, `max_skylight_u`, `backstop_factor`.
- `house.components`: `id`, `type` (ceiling, wall, floor, basement_wall, window, skylight, door, slab) and `gross_area` for opaque parts, `unit_area` plus `parent` for windows, doors and skylights, `perimeter` and `stated_f` for slabs, `stated_net_area`, `stated_u`, `shgc`, `glass_fraction` (doors) and for walls an `assembly`: `{"kind": "wood_frame", "spacing": 16 or 24, "stud": "2x4" or "2x6", "cavity_r": N, "ci_r": N}` or `{"kind": "declared"}`.
- `house.stated` (optional): `proposed_total`, `code_total`, `passes`, `area_weighted_shgc`, `area_weighted_u`.

Output is one line per finding, `<file>:<component-or-total> <check-id> <severity>: <message>`, then `files: F, cases: C, errors: X, warnings: W`. Exit 0: no `error`. Exit 1: at least one `error`. Exit 2: unreadable or non-UTF-8 input, invalid JSON, a missing `code_table`, an unknown component type, an opening without a valid parent, a negative area, `tc` without `f_slab`, or another invalid field (one `error:` line on stderr, nothing on stdout).

## Checks

- `areas`: walls and ceilings are gross areas; windows, doors and skylights are subtracted once. Errors for openings larger than their parent, a wrong `stated_net_area`, and stated totals that count the openings twice (both totals are shown).
- `assembly-u`: wood-frame walls are recomputed with the parallel-path method of PNNL-28584 (framing fraction 0.25 at 16 in. and 0.22 at 24 in., Rs 0.83, Rw 4.38 for 2x4 and 6.88 for 2x6, cavity R plus 0.9 below R-11), rounded to 3 decimals. A stated U equal to 1/cavity R is called out as "cavity R inverted". Walls with continuous insulation are not recomputed and use the stated U.
- `tradeoff`: code total is the sum of code U times net area (plus `f_slab` times slab perimeter for `tc`); the proposed total uses the assembly U values. Stated totals must be within 0.01 and `passes` must agree. An optional backstop factor is reported and enforced.
- `fenestration`: area-weighted SHGC (windows, skylights and doors with `glass_fraction` above 0.5), vertical fenestration U and skylight U against the declared limits, and the stated averages (within 0.001).

Open facts: the IECC caps and section numbers are taken as declared; the PNNL equation for walls with insulating sheathing is unresolved, so those walls are not recomputed; glazed doors count when `glass_fraction` is above 0.5.

## Contributing

Bug reports and sanitized fixtures are welcome. Open an [issue](https://github.com/bde-labs/envelope-ua-check/issues) or start a [discussion](https://github.com/bde-labs/envelope-ua-check/discussions). Run `bash check` from the repository root to verify all tests offline.
