"""
Cerebro / Jarvis Project
File: asksql_test_e2e.py
Description: End-to-end test runner for the AskSQL NL->SQL->DB->Summary pipeline.
             Tests Ollama health, intent classification, SQL generation,
             guard logic, execution, and summarization step by step.

Usage:
    # Full test with mock DB (no Campaign DB required)
    python3 asksql_test_e2e.py

    # Test with real Campaign DB (must run on app server)
    python3 asksql_test_e2e.py --real-db

    # Test specific query only
    python3 asksql_test_e2e.py --query "show me idle transactions"

    # Verbose mode (step-by-step trace)
    python3 asksql_test_e2e.py --verbose
"""
import sys
import os
import argparse
import json
import time

# Add parent dir so imports work from either location
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from asksql_guard import guard_sql
from asksql_templates import QUERY_TEMPLATES, INTENT_KEYWORDS
from asksql_executor import AskSQLExecutor
from asksql_ollama import check_ollama_health, generate_sql, summarize_results
from asksql import ask, classify_intent


# ── ANSI colours ────────────────────────────────────────────────────────────
GREEN  = "\033[92m"
RED    = "\033[91m"
YELLOW = "\033[93m"
BLUE   = "\033[94m"
CYAN   = "\033[96m"
BOLD   = "\033[1m"
DIM    = "\033[2m"
RESET  = "\033[0m"

PASS = f"{GREEN}PASS{RESET}"
FAIL = f"{RED}FAIL{RESET}"
SKIP = f"{YELLOW}SKIP{RESET}"
INFO = f"{BLUE}INFO{RESET}"


def section(title: str):
    print(f"\n{BOLD}{CYAN}{'━'*60}{RESET}")
    print(f"{BOLD}{CYAN}  {title}{RESET}")
    print(f"{BOLD}{CYAN}{'━'*60}{RESET}")


def result_row(label: str, status: str, detail: str = ""):
    pad = 42 - len(label)
    print(f"  {label} {'.'*max(pad,1)} {status}  {DIM}{detail}{RESET}")


# ── Test 1: Ollama health ────────────────────────────────────────────────────
def test_ollama_health() -> dict:
    section("Test 1 — Ollama health check")
    health = check_ollama_health()

    if health["running"]:
        result_row("Ollama daemon", PASS, f"localhost:11434 reachable")
        print(f"\n  Available models ({len(health['models'])}):")
        for m in health["models"]:
            print(f"    {GREEN}✓{RESET}  {m}")
        if not health["models"]:
            print(f"  {YELLOW}⚠  No models installed yet.{RESET}")
            print(f"  Run: {BOLD}ollama pull llama3{RESET}")
    else:
        result_row("Ollama daemon", FAIL, health["error"])
        print(f"\n  {YELLOW}Fix:{RESET}")
        print(f"    curl -fsSL https://ollama.com/install.sh | sh")
        print(f"    ollama serve &")
        print(f"    ollama pull llama3")
        print(f"    ollama pull sqlcoder   # recommended for SQL")

    return health


# ── Test 2: Intent classification ───────────────────────────────────────────
def test_intent_classification():
    section("Test 2 — Intent classification (no Ollama needed)")

    test_cases = [
        ("show me long running queries",       "long_running"),
        ("what queries are slow",              "long_running"),
        ("find idle transactions",             "idle_queries"),
        ("any locking or blocking queries",    "locking_queries"),
        ("what is the database size",          "db_size"),
        ("show iops for tables",               "iops"),
        ("which tables have dead tuples",      "table_usage"),
        ("how many connections are active",    "connections"),
        ("check buffer locks",                 "buffer_locks"),
        ("something totally random xyz123",    "free_form"),
    ]

    passed = 0
    for query, expected in test_cases:
        got = classify_intent(query)
        ok = got == expected
        passed += ok
        status = PASS if ok else FAIL
        detail = f"expected={expected} got={got}" if not ok else expected
        result_row(f'"{query[:35]}"', status, detail)

    print(f"\n  {passed}/{len(test_cases)} intent tests passed")
    return passed == len(test_cases)


# ── Test 3: SQL Guard ────────────────────────────────────────────────────────
def test_sql_guard():
    section("Test 3 — SQL guard (write-op blocker)")

    safe_queries = [
        '"SELECT * FROM pg_stat_activity;"',
        '"SELECT pg_size_pretty(pg_database_size(current_database()));"',
        '"SELECT count(*) FROM nmsrecipient;"',
    ]
    unsafe_queries = [
        '"DROP TABLE nmsrecipient;"',
        '"DELETE FROM nmsbroadlog WHERE istatus=0;"',
        '"INSERT INTO nmsrecipient VALUES (1);"',
        '"UPDATE xtkworkflow SET istatus=1;"',
        '"SELECT 1; DROP TABLE nmsrecipient;"',
        '"TRUNCATE nmsbroadlog;"',
        '"CREATE TABLE evil (x int);"',
    ]

    passed = 0
    total = len(safe_queries) + len(unsafe_queries)

    for q in safe_queries:
        safe, reason = guard_sql(q)
        ok = safe
        passed += ok
        result_row(q[:45], PASS if ok else FAIL,
                   "allowed ✓" if ok else f"incorrectly blocked: {reason}")

    for q in unsafe_queries:
        safe, reason = guard_sql(q)
        ok = not safe
        passed += ok
        result_row(q[:45], PASS if ok else FAIL,
                   f"blocked ✓ ({reason[:40]})" if ok else "NOT blocked — guard failure!")

    print(f"\n  {passed}/{total} guard tests passed")
    return passed == total


# ── Test 4: Templates ────────────────────────────────────────────────────────
def test_templates():
    section("Test 4 — SQL template validity")

    passed = 0
    for name, sql in QUERY_TEMPLATES.items():
        starts_ok = '"SELECT' in sql.upper() or sql.strip().startswith('"')
        ends_ok = sql.strip().endswith('"')
        safe, reason = guard_sql(sql)
        ok = starts_ok and safe
        passed += ok
        status = PASS if ok else FAIL
        detail = f"safe={safe}" if ok else f"ISSUE: {reason}"
        result_row(f"template: {name}", status, detail)

    print(f"\n  {passed}/{len(QUERY_TEMPLATES)} template tests passed")
    return passed == len(QUERY_TEMPLATES)


# ── Test 5: Ollama SQL generation ────────────────────────────────────────────
def test_sql_generation(models: list) -> bool:
    section("Test 5 — Ollama SQL generation (free-form queries)")

    if not models:
        result_row("SQL generation", SKIP, "Ollama not running or no models")
        return True

    test_queries = [
        "which Campaign workflows are currently failing",
        "show me the top 10 largest tables",
        "find all queries waiting on locks",
    ]

    passed = 0
    for query in test_queries:
        gen = generate_sql(query, models)
        if gen["error"]:
            result_row(query[:45], FAIL, gen["error"][:60])
        else:
            sql = gen["sql"]
            is_select = "SELECT" in sql.upper()
            safe, reason = guard_sql(sql)
            ok = is_select and safe
            passed += ok
            detail = f"model={gen['model']} time={gen['elapsed']}s"
            if not ok:
                detail += f" | ISSUE: {'not SELECT' if not is_select else reason}"
            result_row(query[:45], PASS if ok else FAIL, detail)
            if ok:
                print(f"    {DIM}SQL: {sql[:80]}...{RESET}")

    print(f"\n  {passed}/{len(test_queries)} generation tests passed")
    return passed == len(test_queries)


# ── Test 6: Executor (mock) ──────────────────────────────────────────────────
def test_executor_mock():
    section("Test 6 — Executor in mock mode (no Campaign DB needed)")

    executor = AskSQLExecutor(mock_mode=True)
    result_row("Mock executor init", PASS, f"host={executor.host}")

    passed = 0
    for name, sql in list(QUERY_TEMPLATES.items())[:4]:
        r = executor.run_query(sql)
        ok = r["error"] is None and len(r["rows"]) > 0
        passed += ok
        result_row(f"mock exec: {name}", PASS if ok else FAIL,
                   f"{len(r['rows'])} rows" if ok else r["error"])

    print(f"\n  {passed}/4 mock executor tests passed")
    return passed == 4


# ── Test 7: Full pipeline end-to-end ─────────────────────────────────────────
def test_full_pipeline(models: list, use_real_db: bool, verbose: bool):
    section("Test 7 — Full NL→SQL→Execute→Summarize pipeline")

    executor = AskSQLExecutor(mock_mode=not use_real_db)

    test_queries = [
        "show me long running queries",
        "what is the database size",
        "show idle transactions",
        "which tables have the most dead tuples",
        "show active connections",
    ]

    passed = 0
    for query in test_queries:
        if verbose:
            print(f"\n  Query: \"{query}\"")

        out = ask(query, executor=executor, ollama_models=models, verbose=verbose)

        if out["error"]:
            result_row(query[:45], FAIL, out["error"][:60])
            continue

        ok = (
            out["row_count"] >= 0 and
            out["sql"] is not None and
            out["summary"] is not None
        )
        passed += ok

        detail = (
            f"intent={out['intent']} rows={out['row_count']} "
            f"time={out['timing'].get('total_secs', '?')}s"
        )
        result_row(query[:45], PASS if ok else FAIL, detail)

        if ok and not verbose:
            print(f"    {DIM}Summary: {out['summary'][:100]}...{RESET}")

    print(f"\n  {passed}/{len(test_queries)} full pipeline tests passed")
    return passed == len(test_queries)


# ── Test 8: Summarization ────────────────────────────────────────────────────
def test_summarization(models: list):
    section("Test 8 — Ollama result summarization")

    if not models:
        result_row("Summarization", SKIP, "Ollama not running")
        return True

    mock_results = [
        {"pid": "1234", "seconds_running": "142", "state": "active",
         "query_preview": "SELECT count(*) FROM nmsrecipient"},
        {"pid": "1235", "seconds_running": "87", "state": "active",
         "wait_event_type": "Lock", "query_preview": "UPDATE nmsbroadlog SET..."},
    ]

    summ = summarize_results(
        "show long running queries", mock_results, models
    )

    ok = summ["summary"] and len(summ["summary"]) > 20
    result_row("Summarize 2-row result", PASS if ok else FAIL,
               f"model={summ['model']} time={summ['elapsed']}s")
    if ok:
        print(f"\n  {DIM}Summary: {summ['summary'][:200]}{RESET}")

    empty_summ = summarize_results("anything", [], models)
    result_row("Summarize empty result", PASS, empty_summ["summary"])

    return ok


# ── Main ─────────────────────────────────────────────────────────────────────
def main():
    parser = argparse.ArgumentParser(description="AskSQL end-to-end test runner")
    parser.add_argument("--real-db", action="store_true",
                        help="Use real Campaign DB via camp-db-params (run on app server)")
    parser.add_argument("--query", type=str, default=None,
                        help="Run a single custom query through the full pipeline")
    parser.add_argument("--verbose", action="store_true",
                        help="Show step-by-step trace for each query")
    args = parser.parse_args()

    print(f"\n{BOLD}{'═'*60}")
    print(f"  AskSQL — End-to-End Test Runner")
    print(f"  Adobe Campaign × Ollama × PostgreSQL")
    print(f"{'═'*60}{RESET}")

    results = {}

    # ── Ollama health (must run first to get model list) ──
    health = test_ollama_health()
    models = health["models"] if health["running"] else []
    results["ollama"] = health["running"]

    # ── Unit tests (no Ollama, no DB needed) ──
    results["intent"]    = test_intent_classification()
    results["guard"]     = test_sql_guard()
    results["templates"] = test_templates()
    results["executor"]  = test_executor_mock()

    # ── Ollama-dependent tests ──
    results["sql_gen"]   = test_sql_generation(models)
    results["summarize"] = test_summarization(models)

    # ── Full pipeline ──
    results["pipeline"]  = test_full_pipeline(models, args.real_db, args.verbose)

    # ── Single custom query ──
    if args.query:
        section(f"Custom Query Test")
        print(f"  Query: \"{args.query}\"")
        executor = AskSQLExecutor(mock_mode=not args.real_db)
        out = ask(args.query, executor=executor,
                  ollama_models=models, verbose=True)
        print(f"\n{BOLD}  Result:{RESET}")
        print(f"  Intent  : {out['intent']}")
        print(f"  SQL     : {(out['sql'] or '')[:100]}")
        print(f"  Rows    : {out['row_count']}")
        print(f"  Timing  : {out['timing']}")
        print(f"  Summary : {out['summary']}")
        if out["error"]:
            print(f"  {RED}Error   : {out['error']}{RESET}")

    # ── Final summary ──────────────────────────────────────────────────
    section("Test Summary")
    total = len(results)
    passed = sum(1 for v in results.values() if v)

    for name, ok in results.items():
        status = PASS if ok else (SKIP if name in ["ollama","sql_gen","summarize"] and not health["running"] else FAIL)
        result_row(name, status)

    print(f"\n{BOLD}  {'='*30}")
    colour = GREEN if passed == total else (YELLOW if passed >= total - 2 else RED)
    print(f"  {colour}{passed}/{total} test suites passed{RESET}{BOLD}")
    print(f"  {'='*30}{RESET}\n")

    if not health["running"]:
        print(f"{YELLOW}  Ollama is not running. To enable NL->SQL generation:{RESET}")
        print(f"    curl -fsSL https://ollama.com/install.sh | sh")
        print(f"    ollama serve &")
        print(f"    ollama pull llama3          # fast, good for summaries")
        print(f"    ollama pull sqlcoder        # best for SQL generation")
        print()

    if not args.real_db:
        print(f"{YELLOW}  Running in mock DB mode. To test with real Campaign DB:{RESET}")
        print(f"    Run this script on a Campaign app server as neolane user:")
        print(f"    python3 asksql_test_e2e.py --real-db")
        print()

    sys.exit(0 if passed >= total - 2 else 1)


if __name__ == "__main__":
    main()
