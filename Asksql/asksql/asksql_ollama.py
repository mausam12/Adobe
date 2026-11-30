"""
Cerebro / Jarvis Project
File: asksql_ollama.py
Description: Ollama LLM integration for NL->SQL generation and result summarization.
             Includes connection health check, model fallback, and structured prompt.
"""
import requests
import json
import time

OLLAMA_BASE_URL = "http://localhost:11434"
OLLAMA_GENERATE_URL = f"{OLLAMA_BASE_URL}/api/generate"
OLLAMA_TAGS_URL = f"{OLLAMA_BASE_URL}/api/tags"

# Model preference order - falls back if primary not available
SQL_MODEL_PREFERENCE = ["sqlcoder", "llama3", "llama3.2", "mistral", "gemma"]
SUMMARY_MODEL_PREFERENCE = ["llama3", "llama3.2", "mistral", "gemma", "sqlcoder"]

# Injected into every SQL generation prompt
SCHEMA_CONTEXT = """
You are a PostgreSQL expert for Adobe Campaign (Neolane).

Available diagnostic views:
- pg_stat_activity      : running queries, states, wait events, pids
- pg_locks              : lock information, blocking relationships
- pg_statio_user_tables : block-level IO per table
- pg_stat_user_tables   : row counts, vacuum/analyze timestamps, seq/idx scan counts
- pg_database           : database sizes, names
- pg_stat_statements    : aggregated query stats (if installed)

Campaign table naming conventions:
- nms* : core Campaign tables (nmsrecipient, nmsdelivery, nmsbroadlog)
- xtk* : framework tables (xtkworkflow, xtkjoblog, xtkoperator)
- cus* : customer custom tables
- wk*  : workflow temp tables (usually excluded from bloat checks)

Rules you MUST follow:
1. Generate ONLY a single SELECT statement
2. Never use INSERT, UPDATE, DELETE, DROP, TRUNCATE, ALTER, CREATE, GRANT
3. Output ONLY the SQL — no explanation, no markdown, no backticks
4. Wrap the entire query in double quotes for psql CLI compatibility
5. Use table aliases for readability
6. Add LIMIT clauses (max 50 rows) to prevent runaway result sets
"""


def check_ollama_health() -> dict:
    """
    Check if Ollama is running and return available models.
    Returns: {"running": bool, "models": list, "error": str}
    """
    try:
        resp = requests.get(OLLAMA_TAGS_URL, timeout=5)
        if resp.status_code == 200:
            models = [m["name"] for m in resp.json().get("models", [])]
            return {"running": True, "models": models, "error": None}
        return {"running": False, "models": [], "error": f"HTTP {resp.status_code}"}
    except requests.exceptions.ConnectionError:
        return {"running": False, "models": [],
                "error": "Cannot connect to Ollama at localhost:11434. "
                         "Run: ollama serve"}
    except Exception as e:
        return {"running": False, "models": [], "error": str(e)}


def pick_model(preference_list: list, available_models: list) -> str:
    """Pick best available model from preference list."""
    for pref in preference_list:
        for available in available_models:
            if pref in available.lower():
                return available
    if available_models:
        return available_models[0]
    return None


def _call_ollama(model: str, prompt: str, timeout: int = 60) -> str:
    """Raw Ollama API call with timing."""
    start = time.time()
    resp = requests.post(OLLAMA_GENERATE_URL, json={
        "model": model,
        "prompt": prompt,
        "stream": False,
        "options": {
            "temperature": 0.1,   # low temp = deterministic SQL
            "num_predict": 300,
        }
    }, timeout=timeout)
    resp.raise_for_status()
    elapsed = round(time.time() - start, 2)
    return resp.json()["response"].strip(), elapsed


def generate_sql(user_query: str, available_models: list) -> dict:
    """
    Generate SQL from natural language using Ollama.
    Returns: {"sql": str, "model": str, "elapsed": float, "error": str}
    """
    model = pick_model(SQL_MODEL_PREFERENCE, available_models)
    if not model:
        return {"sql": None, "model": None, "elapsed": 0,
                "error": "No models available. Run: ollama pull llama3"}

    prompt = (
        f"{SCHEMA_CONTEXT}\n\n"
        f"User question: {user_query}\n\n"
        f"Generate a single SELECT query wrapped in double quotes. SQL only:"
    )

    try:
        raw, elapsed = _call_ollama(model, prompt)

        # Clean up common LLM output artifacts
        sql = raw.strip()
        for prefix in ["```sql", "```", "SQL:", "Query:"]:
            if sql.lower().startswith(prefix.lower()):
                sql = sql[len(prefix):].strip()
        for suffix in ["```"]:
            if sql.endswith(suffix):
                sql = sql[:-len(suffix)].strip()

        # Ensure double-quote wrapping for exec_sql() compatibility
        if not sql.startswith('"'):
            sql = '"' + sql
        if not sql.endswith('"'):
            sql = sql + '"'

        return {"sql": sql, "model": model, "elapsed": elapsed, "error": None}

    except Exception as e:
        return {"sql": None, "model": model, "elapsed": 0, "error": str(e)}


def summarize_results(user_query: str, results: list, available_models: list) -> dict:
    """
    Summarize SQL query results in plain English for a Campaign ops engineer.
    Returns: {"summary": str, "model": str, "elapsed": float}
    """
    if not results:
        return {"summary": "Query returned no results.", "model": None, "elapsed": 0}

    model = pick_model(SUMMARY_MODEL_PREFERENCE, available_models)
    if not model:
        return {"summary": f"Found {len(results)} rows. (Ollama unavailable for summary)",
                "model": None, "elapsed": 0}

    preview = results[:5]
    prompt = (
        f"You are a Campaign ops engineer assistant.\n"
        f"User asked: {user_query}\n"
        f"Query returned {len(results)} rows. First {len(preview)} rows:\n"
        f"{json.dumps(preview, indent=2, default=str)}\n\n"
        f"Write a 2-3 sentence plain English summary of what these results mean "
        f"for a Campaign operations engineer. Focus on actionable insights. "
        f"Be concise and specific:"
    )

    try:
        summary, elapsed = _call_ollama(model, prompt, timeout=30)
        return {"summary": summary, "model": model, "elapsed": elapsed}
    except Exception as e:
        row_summary = f"Found {len(results)} rows."
        if results:
            first = results[0]
            row_summary += f" Sample: {first}"
        return {"summary": row_summary, "model": model, "elapsed": 0}
