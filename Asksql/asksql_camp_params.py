"""
Cerebro / Jarvis Project
File: asksql_camp_params.py
Description: camp-db-params connection mode for AskSQL.
             Mirrors rds_bloat_check_utils.py and the Ansible playbook pattern exactly.

How it works (same as Ansible playbook):
  shell: camp-db-params -e | grep PGPASSWORD | cut -d"'" -f2

camp-db-params output (with -e flag = export format):
  export PGHOST='aswatson-rt-prod7.chgnf24yggfh.eu-west-1.rds.amazonaws.com'
  export PGDATABASE='aswatsonrtprod7'
  export PGUSER='aswatsonrtprod7'
  export PGPASSWORD='w6BNwrCTPkv3'

Without -e flag (Python dict format, used by rds_bloat_check_utils.py):
  {'dbname': 'aswatsonrtprod7', 'host': 'aswatson-rt-prod7.xxx.rds.amazonaws.com',
   'password': 'w6BNwrCTPkv3', 'user': 'aswatsonrtprod7'}

Usage:
  # On any Campaign app server — no Vault, no ACI, no psycopg2 needed
  from asksql_camp_params import CampParamsProxy
  from asksql import ask

  proxy = CampParamsProxy()
  if proxy.available():
      out = ask("show long running queries", connection_proxy=proxy)
      print(out["summary"])

CLI:
  python3 asksql_camp_params.py                              # interactive
  python3 asksql_camp_params.py --query "show long running"  # single query
  python3 asksql_camp_params.py --check                      # connectivity check only
"""

import os
import sys
import json
import argparse
from subprocess import Popen, PIPE, STDOUT, run, PIPE as SPIPE

# Add project paths
_HERE         = os.path.dirname(os.path.abspath(__file__))
_PROJECT_ROOT = os.path.dirname(_HERE)
_CWD          = os.getcwd()
for p in [_PROJECT_ROOT, _CWD, _HERE]:
    if p not in sys.path:
        sys.path.insert(0, p)

CAMP_DB_PARAMS = "/usr/sbin/camp-db-params"
DELIMITER      = "~"

# ─────────────────────────────────────────────────────────────────────────────
# camp-db-params runner
# Mirrors rds_bloat_check_utils.Utils.is_db_env_set() exactly
# ─────────────────────────────────────────────────────────────────────────────

def run_camp_db_params() -> dict:
    """
    Run camp-db-params and return a dict with host/user/password/dbname.

    Tries two output formats:
    1. No flag → Python dict: {'host':..., 'user':..., 'password':..., 'dbname':...}
       (used by rds_bloat_check_utils.py)
    2. -e flag → export lines: export PGHOST='...'
       (used by Ansible playbook and check_db_buffer_lock_status.yml)
    """
    # Format 1: Python dict (same as rds_bloat_check_utils.py)
    result = run(CAMP_DB_PARAMS, stdout=SPIPE, stderr=SPIPE,
                 universal_newlines=True, shell=True)

    if result.returncode == 0 and result.stdout.strip():
        try:
            raw = result.stdout.strip().replace("'", '"')
            data = json.loads(raw)
            return {
                "host":     data.get("host", ""),
                "user":     data.get("user", ""),
                "password": data.get("password", ""),
                "dbname":   data.get("dbname", ""),
                "source":   "camp-db-params (dict mode)",
            }
        except json.JSONDecodeError:
            pass

    # Format 2: export lines (Ansible pattern: camp-db-params -e)
    result_e = run(f"{CAMP_DB_PARAMS} -e", stdout=SPIPE, stderr=SPIPE,
                   universal_newlines=True, shell=True)

    if result_e.returncode == 0 and result_e.stdout.strip():
        data = {}
        for line in result_e.stdout.strip().splitlines():
            # export PGHOST='xxx.rds.amazonaws.com'
            if "=" in line:
                key, _, val = line.partition("=")
                key = key.replace("export ", "").strip()
                val = val.strip().strip("'").strip('"')
                if key == "PGHOST":     data["host"]     = val
                if key == "PGUSER":     data["user"]     = val
                if key == "PGPASSWORD": data["password"] = val
                if key == "PGDATABASE": data["dbname"]   = val
        if data.get("host"):
            data["source"] = "camp-db-params -e (export mode)"
            return data

    # Format 3: already set in environment (eval'd earlier in shell)
    if os.getenv("PGHOST"):
        return {
            "host":     os.getenv("PGHOST", ""),
            "user":     os.getenv("PGUSER", ""),
            "password": os.getenv("PGPASSWORD", ""),
            "dbname":   os.getenv("PGDATABASE", ""),
            "source":   "PGHOST/PGUSER/PGPASSWORD/PGDATABASE env vars",
        }

    return {}


# ─────────────────────────────────────────────────────────────────────────────
# Connection proxy — wraps psql CLI exactly like rds_bloat_check_utils.exec_sql
# ─────────────────────────────────────────────────────────────────────────────

class CampParamsProxy:
    """
    Runs SQL via psql CLI using credentials from camp-db-params.
    Identical execution path to rds_bloat_check_utils.Utils.exec_sql().

    Requires:
      - camp-db-params installed (/usr/sbin/camp-db-params)
      - psql installed
      - Running on a Campaign app server (or PGHOST/PGPASSWORD already exported)
    """

    def __init__(self):
        self._creds = None
        self._load()

    def _load(self):
        creds = run_camp_db_params()
        if creds:
            self._creds = creds
            # Set env vars so psql picks up PGPASSWORD automatically
            # (same as: eval $(camp-db-params -e) in shell)
            os.environ["PGHOST"]     = creds["host"]
            os.environ["PGUSER"]     = creds["user"]
            os.environ["PGPASSWORD"] = creds["password"]
            os.environ["PGDATABASE"] = creds["dbname"]

    def available(self) -> bool:
        """True if camp-db-params worked and we have a host."""
        return bool(self._creds and self._creds.get("host"))

    @property
    def host(self) -> str:
        return self._creds.get("host", "") if self._creds else ""

    @property
    def database(self) -> str:
        return self._creds.get("dbname", "") if self._creds else ""

    @property
    def user(self) -> str:
        return self._creds.get("user", "") if self._creds else ""

    @property
    def source(self) -> str:
        return self._creds.get("source", "") if self._creds else "not available"

    def run_query(self, sql_cmd: str) -> dict:
        """
        Execute SQL via psql CLI.
        Mirrors rds_bloat_check_utils.Utils.exec_sql() exactly.

        sql_cmd: double-quote wrapped SQL string e.g. '"SELECT 1;"'
        Returns: {"rows": list[dict], "error": str|None, "host": str, "database": str}
        """
        if not self.available():
            return {"rows": [], "error": "camp-db-params not available",
                    "host": "", "database": ""}

        host   = self._creds["host"]
        user   = self._creds["user"]
        dbname = self._creds["dbname"]

        # Exactly as rds_bloat_check_utils.exec_sql() builds the command:
        # psql -d {dbname} -U {user} -h {host} -F '~' --no-align -c {sql_cmd} | grep -v row
        psql_cmd = (
            f"psql -d {dbname} -U {user} -h {host} "
            f"-F '{DELIMITER}' --no-align -c {sql_cmd} | grep -v row"
        )

        sql_exe = Popen(psql_cmd, shell=True, stdout=PIPE, stderr=STDOUT)
        stdout, _ = sql_exe.communicate()

        if sql_exe.returncode != 0:
            output = stdout.decode("utf-8", errors="replace").strip()
            return {"rows": [], "error": output, "host": host, "database": dbname}

        raw = stdout.decode("utf-8", errors="replace")
        lines = [l for l in raw.split("\n") if l.strip()]

        if len(lines) < 1:
            return {"rows": [], "error": None, "host": host, "database": dbname}

        # Parse tilde-delimited output: first line = headers, rest = data
        headers = [h.strip() for h in lines[0].split(DELIMITER)]
        rows = []
        for line in lines[1:]:
            vals = [v.strip() for v in line.split(DELIMITER)]
            if len(vals) == len(headers):
                rows.append(dict(zip(headers, vals)))

        return {"rows": rows, "error": None, "host": host, "database": dbname}

    def ping(self) -> dict:
        """Quick connectivity check."""
        if not self.available():
            return {"ok": False, "error": "camp-db-params not available"}

        result = self.run_query(
            '"SELECT version(), current_database(), '
            'pg_size_pretty(pg_database_size(current_database()));"'
        )
        if result["error"]:
            return {"ok": False, "error": result["error"],
                    "host": self.host, "database": self.database}

        row = result["rows"][0] if result["rows"] else {}
        vals = list(row.values())
        return {
            "ok":         True,
            "host":       self.host,
            "database":   self.database,
            "user":       self.user,
            "pg_version": vals[0].split(",")[0].strip() if vals else "?",
            "db_size":    vals[2] if len(vals) > 2 else "?",
            "source":     self.source,
        }


# ─────────────────────────────────────────────────────────────────────────────
# CLI — run directly on a Campaign app server
# ─────────────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="AskSQL via camp-db-params — run on Campaign app server"
    )
    parser.add_argument("--query", "-q", help="NL query to run")
    parser.add_argument("--check", action="store_true",
                        help="Connectivity check only")
    args = parser.parse_args()

    GREEN = "\033[92m"; RED = "\033[91m"; CYAN = "\033[96m"
    BOLD  = "\033[1m";  DIM = "\033[2m"; RESET = "\033[0m"

    proxy = CampParamsProxy()

    if not proxy.available():
        print(f"\n{RED}✗ camp-db-params not available.{RESET}")
        print(f"  Either not on a Campaign app server,")
        print(f"  or camp-db-params not installed at {CAMP_DB_PARAMS}")
        print(f"\n  Fix: sudo apt-get install python-campadm")
        print(f"  Or:  eval $(camp-db-params -e) and re-run")
        sys.exit(1)

    print(f"\n{BOLD}camp-db-params{RESET} → credentials loaded")
    print(f"  Source  : {proxy.source}")
    print(f"  Host    : {proxy.host}")
    print(f"  Database: {proxy.database}")
    print(f"  User    : {proxy.user}")

    # Ping
    result = proxy.ping()
    if result["ok"]:
        print(f"\n{GREEN}✓ Connected{RESET}")
        print(f"  PG version : {result['pg_version']}")
        print(f"  DB size    : {result['db_size']}")
    else:
        print(f"\n{RED}✗ Connection failed: {result['error']}{RESET}")
        sys.exit(1)

    if args.check:
        return

    # Ollama
    try:
        from asksql_ollama import check_ollama_health
        h = check_ollama_health()
        ollama_models = h["models"] if h["running"] else []
    except Exception:
        ollama_models = []

    # Single query
    if args.query:
        from asksql import ask
        out = ask(args.query, connection_proxy=proxy, ollama_models=ollama_models)
        if out.get("error"):
            print(f"\n{RED}✗ {out['error']}{RESET}")
        else:
            print(f"\n{DIM}Intent: {out['intent']}  Rows: {out['row_count']}  "
                  f"Time: {out['timing'].get('total_secs','?')}s{RESET}")
            for row in out["rows"][:5]:
                print(f"  {row}")
            if out.get("summary"):
                print(f"\n{BOLD}Summary:{RESET} {out['summary']}")
        return

    # Interactive CLI
    from asksql_templates import QUERY_TEMPLATES
    from asksql import ask, classify_intent

    print(f"\n{BOLD}{CYAN}{'═'*60}")
    print(f"  AskSQL — camp-db-params mode")
    print(f"{'═'*60}{RESET}")
    print(f"  {DIM}Ollama : {'✓ ' + str(ollama_models[:2]) if ollama_models else '✗ (templates only)'}{RESET}")
    print(f"  {DIM}Type a question, 'list' for all intents, 'exit' to quit{RESET}\n")

    while True:
        try:
            q = input(f"{GREEN}Ask>{RESET} ").strip()
        except (KeyboardInterrupt, EOFError):
            print("\nBye.")
            break
        if not q or q.lower() in ("exit", "quit", "q"):
            print("Bye.")
            break
        if q.lower() == "list":
            for k in QUERY_TEMPLATES:
                print(f"  · {k.replace('_', ' ')}")
            print()
            continue

        out = ask(q, connection_proxy=proxy, ollama_models=ollama_models)
        if out.get("error"):
            print(f"\n  {RED}✗ {out['error']}{RESET}\n")
        else:
            print(f"\n  {DIM}Intent: {out['intent']}  "
                  f"Rows: {out['row_count']}  "
                  f"Time: {out['timing'].get('total_secs','?')}s{RESET}")
            for row in out["rows"][:5]:
                print(f"  {row}")
            if out.get("summary"):
                print(f"\n  {BOLD}Summary:{RESET} {out['summary']}")
            print()


if __name__ == "__main__":
    main()
