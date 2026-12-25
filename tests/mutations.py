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
    ("src/aerotab/navdata.py", "    if len(matches) > 1:", "    if False:",
     "test_cyrillic_letter_with_two_readings_is_not_chosen_silently"),
    ("src/aerotab/navdata.py", "if cycles.index(from_cycle) >= cycles.index(to_cycle):", "if False:",
     "test_reversed_or_equal_cycles_are_refused"),
    ("src/aerotab/airports.py", "cards.sort(key=_aip_backed, reverse=True)", "pass",
     "test_twin_card_with_aip_data_wins_and_the_other_is_named"),
    ("src/aerotab/airports.py", "others = [] if exact else", "others = [] if False else",
     "test_iata_code_wins_over_name_match"),
    ("src/aerotab/navdata.py", "if cycles and current not in cycles:", "if False:",
     "test_airac_status_and_guide"),
    ("src/aerotab/mcp_server.py", "validate_origin=False,", "validate_origin=True,",
     "test_http_accepts_browser_origin_and_rejects_foreign_host"),
    ("src/aerotab/airports.py", 'if k == "LOCAL" and ICAO4.fullmatch(v)}', 'if False}',
     "test_twin_found_by_local_code_and_undated_archive_named"),
    ("src/aerotab/answers.py", 'and "Архив" in s.source]', 'and False]',
     "test_twin_found_by_local_code_and_undated_archive_named"),
    ("src/aerotab/navdata.py", "{', '.join(p['airways'])}", "{', '.join(p['airways'][:6])}",
     "test_point_summary_lists_every_airway_and_counts_hidden_points"),
    ("src/aerotab/navdata.py", 'if len(points) > 5 else ""', 'if False else ""',
     "test_point_summary_lists_every_airway_and_counts_hidden_points"),
    ("src/aerotab/navdata.py", "(active or [latest])[0], day))", "latest, day))",
     "test_airac_status_and_guide"),
    ("src/aerotab/navdata.py", "    if published:\n", "    if False:\n",
     "test_airac_status_and_guide"),
]  # fmt: skip
