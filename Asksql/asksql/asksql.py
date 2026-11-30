"""
Cerebro / Jarvis Project
File: asksql.py
Description: AskSQL agent — NL → SQL → Campaign PostgreSQL → Insights.
             Accepts any connection proxy from asksql_connection.ConnectionRouter.
"""
import os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from asksql_templates import QUERY_TEMPLATES, INTENT_KEYWORDS
from asksql_guard import guard_sql
from asksql_ollama import check_ollama_health, generate_sql, summarize_results


def classify_intent(user_query: str) -> str:
    q = user_query.lower()
    # Check specific intents first that share keywords with broader ones
    if any(p in q for p in ["buffer lock","buffer io","lwlock","buffer wait"]):
        return "buffer_locks"
    if any(p in q for p in ["vacuum progress","vacuum status","vacuum running","vacuum stage"]):
        return "vacuum_progress"
    if any(p in q for p in ["total connections","how many connections","connection limit","max connections"]):
        return "connection_count"
    if any(p in q for p in ["keep results","keep interim","ikeepresult","keepresult"]):
        return "keep_results_check"
    if any(p in q for p in ["paused workflow","paused wkf","workflow paused","old paused"]):
        return "paused_workflows"
    if any(p in q for p in ["failed delivery","failed deliveries","delivery failed"]):
        return "failed_deliveries"
    if any(p in q for p in ["upcoming delivery","projected delivery","scheduled delivery"]):
        return "upcoming_deliveries"
    if any(p in q for p in ["sms processing","sms time","sms performance","sms latency"]):
        return "sms_processing_time"
    if any(p in q for p in ["sms status","sms sent","sms error","sms delivery","sms stats"]):
        return "sms_status"
    if any(p in q for p in ["sms account","external account","who changed sms"]):
        return "sms_account_history"
    if any(p in q for p in ["data retention","retention","purge delay","broadlog purge"]):
        return "data_retention"
    if any(p in q for p in ["temp file","temporary file","pgsql_tmp","temp space"]):
        return "temp_files"
    if any(p in q for p in ["workflow table","wkf tables","grp tables","wkdlv tables","wfgrpdlv"]):
        return "workflow_table_sizes"
    if any(p in q for p in ["upcoming delivery","upcoming deliveries","projected delivery","projected deliveries","next delivery","delivery schedule"]):
        return "upcoming_deliveries"
    for intent, phrases in INTENT_KEYWORDS.items():
        if intent in ("buffer_locks","vacuum_progress","connection_count","keep_results_check",
                      "paused_workflows","failed_deliveries","upcoming_deliveries",
                      "sms_processing_time","sms_status","sms_account_history",
                      "data_retention","temp_files"):
            continue
        if any(p in q for p in phrases):
            return intent
    return "free_form"


def ask(user_query: str,
        connection_proxy=None,
        ollama_models: list = None,
        verbose: bool = False) -> dict:
    """
    Main entry point.

    connection_proxy: any object with .run_query(sql) → {"rows":[], "error":str, "host":str, "database":str}
                      Use ConnectionRouter.get_for_instance() / get_for_host() / get_local()

    Returns dict: query, intent, sql, host, database, row_count, rows, summary, timing, error
    """
    t0 = time.time()
    result = {
        "query": user_query, "intent": None, "sql": None,
        "host": None, "database": None, "row_count": 0,
        "rows": [], "summary": None, "timing": {}, "error": None,
        "ollama_sql_model": None, "ollama_summary_model": None,
    }

    if connection_proxy is None:
        from asksql_connection import ConnectionRouter
        connection_proxy = ConnectionRouter(mock=True).get_local()

    result["host"] = getattr(connection_proxy, "host", "unknown")
    result["database"] = getattr(connection_proxy, "database", "unknown")

    if ollama_models is None:
        h = check_ollama_health()
        ollama_models = h["models"] if h["running"] else []

    # Step 1: classify
    intent = classify_intent(user_query)
    result["intent"] = intent
    if verbose: print(f"  [1] intent → {intent}")

    # Step 2: get SQL
    t_sql = time.time()
    if intent != "free_form":
        sql_cmd = QUERY_TEMPLATES[intent]
        result["sql"] = sql_cmd
        result["timing"]["sql_source"] = "template"
        if verbose: print(f"  [2] template: {intent}")
    else:
        if verbose: print(f"  [2] calling Ollama for SQL...")
        gen = generate_sql(user_query, ollama_models)
        result["ollama_sql_model"] = gen["model"]
        result["timing"]["ollama_sql_secs"] = gen["elapsed"]
        if gen["error"]:
            result["error"] = f"SQL generation failed: {gen['error']}"
            return result
        sql_cmd = gen["sql"]
        result["sql"] = sql_cmd
        result["timing"]["sql_source"] = f"ollama/{gen['model']}"
        if verbose: print(f"  [2] Ollama SQL in {gen['elapsed']}s via {gen['model']}")

    result["timing"]["sql_secs"] = round(time.time() - t_sql, 3)

    # Step 3: guard
    safe, reason = guard_sql(sql_cmd)
    if not safe:
        result["error"] = reason
        if verbose: print(f"  [3] BLOCKED: {reason}")
        return result
    if verbose: print(f"  [3] guard passed ✓")

    # Step 4: execute via connection proxy
    t_exec = time.time()
    if verbose: print(f"  [4] executing against {result['host']}/{result['database']}...")
    exec_result = connection_proxy.run_query(sql_cmd)
    result["timing"]["exec_secs"] = round(time.time() - t_exec, 3)

    if exec_result.get("error"):
        result["error"] = f"Query error: {exec_result['error']}"
        if verbose: print(f"  [4] ERROR: {exec_result['error']}")
        return result

    rows = exec_result.get("rows", [])
    result["rows"] = rows
    result["row_count"] = len(rows)
    if verbose: print(f"  [4] {len(rows)} rows in {result['timing']['exec_secs']}s")

    # Step 5: summarize
    t_sum = time.time()
    summ = summarize_results(user_query, rows, ollama_models)
    result["summary"] = summ["summary"]
    result["ollama_summary_model"] = summ["model"]
    result["timing"]["summary_secs"] = round(time.time() - t_sum, 3)
    result["timing"]["total_secs"] = round(time.time() - t0, 3)
    if verbose: print(f"  [5] summarized in {result['timing']['summary_secs']}s")

    return result
