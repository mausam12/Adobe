"""
Cerebro / Jarvis Project
File: asksql_guard.py
Description: SQL guard - blocks all write operations for AskSQL agent
"""
import re

BLOCKED_PATTERN = re.compile(
    r'\b(INSERT|UPDATE|DELETE|DROP|TRUNCATE|ALTER|CREATE|GRANT|REVOKE|'
    r'COPY|EXEC|EXECUTE|VACUUM|REINDEX|CLUSTER|REFRESH|COMMENT)\b',
    re.IGNORECASE
)

MULTI_STATEMENT_PATTERN = re.compile(r';\s*\S')  # catches "SELECT 1; DROP TABLE"

def guard_sql(sql: str) -> tuple:
    """
    Returns (is_safe: bool, reason: str)
    Blocks write ops, multi-statement injection, and non-SELECT queries.
    """
    sql_stripped = sql.strip().strip('"').strip()

    if MULTI_STATEMENT_PATTERN.search(sql_stripped):
        return False, "Multi-statement queries are not allowed."

    if BLOCKED_PATTERN.search(sql_stripped):
        matched = BLOCKED_PATTERN.search(sql_stripped).group(0).upper()
        return False, f"Operation '{matched}' is not permitted. AskSQL is read-only."

    if not sql_stripped.upper().lstrip('(').startswith("SELECT"):
        return False, "Only SELECT queries are allowed."

    return True, ""
