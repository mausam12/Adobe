"""
Cerebro / Jarvis Project
File: asksql_executor.py
Description: SQL executor that reuses rds_bloat_check_utils.Utils connection pattern.
             Wraps camp-db-params credential resolution + psql shell execution.
"""
import os
import sys

# Allow running from project root where rds_bloat_check_utils.py lives
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

try:
    from rds_bloat_check_utils import Utils
    UTILS_AVAILABLE = True
except ImportError:
    UTILS_AVAILABLE = False


class AskSQLExecutor:
    """
    Thin wrapper around existing Utils class.
    Falls back to a mock mode when running outside a Campaign app server.
    """

    def __init__(self, mock_mode: bool = False):
        self.mock_mode = mock_mode or not UTILS_AVAILABLE

        if not self.mock_mode:
            self.utils = Utils()
            db_ready = self.utils.is_db_env_set()
            if not db_ready:
                print("[WARN] camp-db-params not found. Switching to mock mode.")
                self.mock_mode = True

        if self.mock_mode:
            # For local Ollama testing without a real Campaign DB
            self._host = os.getenv("PGHOST", "mock-rds.campaign.adobe.com")
            self._database = os.getenv("PGDATABASE", "neolane_mock")
            print(f"[MOCK] Running in mock DB mode. Host: {self._host}")

    @property
    def host(self) -> str:
        if self.mock_mode:
            return self._host
        return self.utils.my_pg_host or os.getenv("PGHOST", "unknown")

    @property
    def database(self) -> str:
        if self.mock_mode:
            return self._database
        return self.utils.my_pg_database or os.getenv("PGDATABASE", "unknown")

    def run_query(self, sql_cmd: str) -> dict:
        """
        Execute SQL using same psql shell pattern as rds_bloat_check_utils.
        sql_cmd must be pre-wrapped in double quotes.
        Returns {"rows": list[dict], "error": str, "raw": list}
        """
        if self.mock_mode:
            return self._mock_query(sql_cmd)

        try:
            raw = self.utils.exec_sql(sql_cmd)
        except Exception as e:
            return {"rows": [], "error": str(e), "raw": []}

        if not raw or len(raw) < 2:
            return {"rows": [], "error": None, "raw": raw or []}

        # Parse tilde-delimited output — same delimiter as rds_bloat_check_utils
        try:
            headers = [h.strip() for h in raw[0].split(self.utils.delimiter)]
            rows = []
            for line in raw[1:]:
                if line.strip():
                    values = [v.strip() for v in line.split(self.utils.delimiter)]
                    if len(values) == len(headers):
                        rows.append(dict(zip(headers, values)))
            return {"rows": rows, "error": None, "raw": raw}
        except Exception as e:
            return {"rows": [], "error": f"Parse error: {e}", "raw": raw}

    def _mock_query(self, sql_cmd: str) -> dict:
        """Return realistic mock data for testing without a live DB."""
        sql_lower = sql_cmd.lower()

        if "pg_stat_activity" in sql_lower and "idle" not in sql_lower:
            rows = [
                {"pid": "12345", "usename": "neolane", "datname": "neolane",
                 "seconds_running": "142", "state": "active",
                 "wait_event_type": "None", "wait_event": "None",
                 "query_preview": "SELECT count(*) FROM nmsrecipient WHERE..."},
                {"pid": "12346", "usename": "neolane", "datname": "neolane",
                 "seconds_running": "87", "state": "active",
                 "wait_event_type": "Lock", "wait_event": "relation",
                 "query_preview": "UPDATE nmsbroadlog SET istatus=1 WHERE..."},
            ]
        elif "pg_database" in sql_lower:
            rows = [
                {"database": "neolane", "size": "284 GB", "size_bytes": "304981565440"},
                {"database": "postgres", "size": "8192 bytes", "size_bytes": "8192"},
            ]
        elif "pg_statio" in sql_lower:
            rows = [
                {"table_name": "nmsbroadlog", "heap_blks_read": "2840123",
                 "heap_blks_hit": "98234521", "idx_blks_read": "124500",
                 "idx_blks_hit": "45621000", "cache_hit_ratio": "97.18"},
                {"table_name": "nmsrecipient", "heap_blks_read": "1234567",
                 "heap_blks_hit": "56789012", "idx_blks_read": "98765",
                 "idx_blks_hit": "12345678", "cache_hit_ratio": "97.87"},
            ]
        elif "pg_locks" in sql_lower:
            rows = [
                {"blocked_pid": "12346", "blocked_user": "neolane",
                 "blocking_query": "UPDATE nmsrecipient SET...",
                 "blocked_query": "SELECT * FROM nmsbroadlog WHERE...",
                 "application_name": "nlserver mta"},
            ]
        elif "pg_stat_user_tables" in sql_lower and "n_live_tup" in sql_lower:
            rows = [
                {"table_name": "nmsbroadlog", "live_rows": "45231890",
                 "dead_rows": "1240", "last_vacuum": "2025-04-14 02:00:01",
                 "last_autovacuum": "2025-04-15 03:12:44",
                 "last_analyze": "2025-04-14 02:00:01",
                 "last_autoanalyze": "2025-04-15 03:12:44"},
                {"table_name": "nmsrecipient", "live_rows": "12450000",
                 "dead_rows": "890", "last_vacuum": "2025-04-13 01:30:00",
                 "last_autovacuum": "2025-04-15 01:45:22",
                 "last_analyze": "2025-04-13 01:30:00",
                 "last_autoanalyze": "2025-04-15 01:45:22"},
            ]
        else:
            rows = [{"result": "Query executed (mock)", "sql_preview": sql_cmd[:80]}]

        return {"rows": rows, "error": None, "raw": []}
