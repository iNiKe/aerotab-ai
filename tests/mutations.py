"""Mutation control for the MCP answers — a SPEC for ``~/claude/tools/mutate.py``; not a pytest module.

Run: ``python3 ~/claude/tools/mutate.py tests/mutations.py`` with the project venv's python on PATH.
"""

from pathlib import Path

ROOT = str(Path(__file__).resolve().parents[1])
CMD = [f"{ROOT}/.venv/bin/python", "-B", "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider",
       "tests/test_mcp.py::{test}"]  # fmt: skip

M = [
    ("src/aerotab/airac.py", "+ 1:02d}", ":02d}", "test_airac_cycle_arithmetic"),
    ("src/aerotab/answers.py", "    elif day >= end:", "    elif day > end:",
     "test_airport_by_russian_name_names_stale_cycle_first"),
    ("src/aerotab/answers.py", '        summary = "⚠ " + warnings[0] + "\\n" + summary',
     '        summary = summary + "\\n⚠ " + warnings[0]',
     "test_airport_by_russian_name_names_stale_cycle_first"),
    ("src/aerotab/answers.py", "sources=[*(context or []), *sources]", "sources=sources",
     "test_cyrillic_airway_and_default_comparison"),
    ("src/aerotab/navdata.py", "context=context, data=changed[:limit]",
     "warnings=__import__('aerotab.answers').answers.stale_warnings(context, day), data=changed[:limit]",
     "test_cyrillic_airway_and_default_comparison"),
    ("src/aerotab/airports.py", "        if (hit.iata or \"\").upper() == query", "        if False",
     "test_iata_code_wins_over_name_match"),
    ("src/aerotab/airports.py", '    return exact, TYPE_RANK.get(hit.type or "", 5), 0 if hit.iata else 1',
     "    return exact, 0, 0", "test_airport_by_russian_name_names_stale_cycle_first"),
    ("src/aerotab/navdata.py", '    "А": "A",', '    "А": "Q",', "test_cyrillic_airway_and_default_comparison"),
    ("src/aerotab/airports.py", "    found.sort(key=lambda item: item[0])", "    found.reverse()",
     "test_nearby_sorted_by_distance"),
    ("src/aerotab/answers.py", "    if CYRILLIC.search(message):\n        return message\n", "",
     "test_point_lookup_and_refusals_say_what_to_do"),
    ("src/aerotab/mcp_server.py", "    readOnlyHint=True,", "    readOnlyHint=False,",
     "test_tool_contract_on_both_revisions"),
    ("src/aerotab/navdata.py", 'for key in ("lower", "upper", "distance_km"))',
     'for key in ("nothing",))', "test_cyrillic_airway_and_default_comparison"),
    ("src/aerotab/navdata.py", 'if str(p).endswith("/")]', 'if False]',
     "test_cyrillic_airway_and_default_comparison"),
]  # fmt: skip
