"""
Cerebro / Jarvis Project
File: asksql_connection.py
Description: Multi-tenant Campaign DB connection layer for AskSQL agent.

Supports THREE connection methods — matching exactly how your existing project works:

  Method 1 — ACI + Vault (RECOMMENDED for Jarvis/Cerebro central execution)
             aci.py.get_raw_db_configs()  → RDS host/dbname
             vault.py.read_vault_creds()  → username/password
             psycopg2                     → direct PostgreSQL connection

  Method 2 — camp-db-params via SSH (matches rds_bloat_check.yml Ansible pattern)
             SSH to Campaign app server → eval camp-db-params -e
             Extracts PGHOST/PGUSER/PGPASSWORD/PGDATABASE
             Uses psql CLI (same as rds_bloat_check_utils.Utils.exec_sql)

  Method 3 — camp-db-params local (when running ON the Campaign app server)
             Directly calls /usr/sbin/camp-db-params (same as rds_bloat_check_utils.py)
             Zero-config — reads from env or runs camp-db-params
"""

import os
import sys
import json
import time
import subprocess
from subprocess import Popen, PIPE, STDOUT, run

# ── Optional imports — only needed for Methods 1 and 2 ────────────────────────
try:
    import psycopg2
    import psycopg2.pool
    PSYCOPG2_AVAILABLE = True
except ImportError:
    PSYCOPG2_AVAILABLE = False

# Allow importing from parent project dir (where vault.py, aci.py live)
_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _PROJECT_ROOT)

try:
    from vault import Vault
    VAULT_AVAILABLE = True
except ImportError:
    VAULT_AVAILABLE = False

try:
    from aci import Aci
    ACI_AVAILABLE = True
except ImportError:
    ACI_AVAILABLE = False

try:
    from rds_bloat_check_utils import Utils
    UTILS_AVAILABLE = True
except ImportError:
    UTILS_AVAILABLE = False


# ─────────────────────────────────────────────────────────────────────────────
# Method 1: ACI + Vault → psycopg2
# Best for: running AskSQL centrally from Jarvis/Cerebro
# Mirrors: Jarvisdb.py pattern (Vault creds) + aci.py.get_raw_db_configs()
# ─────────────────────────────────────────────────────────────────────────────

class ACIVaultConnection:
    """
    Resolves tenant → RDS endpoint via ACI API,
    fetches credentials from Vault (same pattern as Jarvisdb.py),
    connects via psycopg2 with read-only enforced.

    Vault path convention (matches your existing secret layout):
      secret/campaign/techops-secrets/tools/techops-tools/db/<instance_name>

    ACI fields used:
      get_raw_db_configs(instance_id) → {'host': ..., 'dbname': ..., 'port': ...}
    """

    # Vault path template — adjust prefix to match your actual layout
    VAULT_PATH_TEMPLATE = "secret/campaign/techops-secrets/tools/techops-tools/db/{instance_name}"

    def __init__(self, env: str = "prod"):
        if not VAULT_AVAILABLE:
            raise ImportError("vault.py not found. Ensure it is in the project root.")
        if not ACI_AVAILABLE:
            raise ImportError("aci.py not found. Ensure it is in the project root.")
        if not PSYCOPG2_AVAILABLE:
            raise ImportError("psycopg2 not installed. Run: pip install psycopg2-binary")

        self.env = env
        self._vlib = Vault()
        self._vault_token = self._vlib.validate_vault_token()
        self._aci = Aci(env)
        self._pools = {}   # instance_name → psycopg2.pool
        self._meta  = {}   # instance_name → {host, dbname, port, region}

    def _resolve_instance(self, instance_name: str) -> dict:
        """
        Look up instance in ACI → get RDS endpoint and dbname.
        Uses get_details_by_instance_name() then get_raw_db_configs().
        """
        if instance_name in self._meta:
            return self._meta[instance_name]

        instance = self._aci.get_details_by_instance_name(instance_name)
        if not instance:
            raise ValueError(f"Instance '{instance_name}' not found in ACI ({self.env})")

        iid = instance.get("instance_id") or instance.get("id")
        db_cfg = self._aci.get_raw_db_configs(iid)
        db_eng = self._aci.get_raw_db_engines(iid)

        # ACI returns different field names across versions — try all variants
        host = (db_cfg.get("host") or db_cfg.get("endpoint") or
                db_cfg.get("rds_endpoint") or db_eng.get("endpoint", ""))
        dbname = (db_cfg.get("dbname") or db_cfg.get("database_name") or
                  instance.get("instance_name", "neolane"))
        port = int(db_cfg.get("port", 5432) or 5432)
        region = instance.get("region") or instance.get("aws_region", "us-east-1")

        meta = {
            "instance_name": instance_name,
            "host": host,
            "dbname": dbname,
            "port": port,
            "region": region,
            "instance_id": iid,
        }
        self._meta[instance_name] = meta
        return meta

    def _get_vault_creds(self, instance_name: str) -> dict:
        """
        Fetch DB username/password from Vault.
        Matches Jarvisdb.py pattern exactly:
          self.vlib.read_vault_creds(vault_token, path).json()['data']
        """
        path = self.VAULT_PATH_TEMPLATE.format(instance_name=instance_name)
        resp = self._vlib.read_vault_creds(self._vault_token, path)
        if resp.status_code != 200:
            raise RuntimeError(
                f"Vault read failed for '{path}': HTTP {resp.status_code}"
            )
        data = resp.json().get("data", {})
        # Try common field name variants
        user = data.get("username") or data.get("user") or data.get("dbuser", "neolane")
        password = data.get("password") or data.get("dbpassword") or data.get("pass", "")
        return {"user": user, "password": password}

    def get_connection(self, instance_name: str):
        """
        Return a read-only psycopg2 connection for the given Campaign instance.
        Pools connections per instance (max 3 — read-only diagnostic use).
        """
        if instance_name not in self._pools:
            meta = self._resolve_instance(instance_name)
            creds = self._get_vault_creds(instance_name)

            self._pools[instance_name] = psycopg2.pool.SimpleConnectionPool(
                minconn=1, maxconn=3,
                host=meta["host"],
                port=meta["port"],
                dbname=meta["dbname"],
                user=creds["user"],
                password=creds["password"],
                sslmode="require",
                connect_timeout=10,
                # Enforce read-only + 30s statement timeout at session level
                options="-c default_transaction_read_only=on "
                        "-c statement_timeout=30000"
            )
            print(f"[ACI+Vault] Connected: {instance_name} → {meta['host']}/{meta['dbname']}")

        return self._pools[instance_name].getconn()

    def release(self, instance_name: str, conn):
        if instance_name in self._pools:
            self._pools[instance_name].putconn(conn)

    def run_query(self, instance_name: str, sql: str) -> dict:
        """
        Execute a SELECT query. sql should NOT be double-quote wrapped
        (psycopg2 takes raw SQL, unlike the psql CLI wrapper).
        """
        # Strip outer double-quotes if they were added for psql CLI compatibility
        sql_clean = sql.strip().strip('"').strip()

        conn = self.get_connection(instance_name)
        try:
            conn.set_session(readonly=True, autocommit=True)
            cur = conn.cursor()
            cur.execute(sql_clean)
            cols = [d[0] for d in cur.description]
            rows = [dict(zip(cols, row)) for row in cur.fetchall()]
            return {"rows": rows, "error": None,
                    "host": self._meta[instance_name]["host"],
                    "database": self._meta[instance_name]["dbname"]}
        except psycopg2.Error as e:
            return {"rows": [], "error": str(e.pgerror or e), "host": "", "database": ""}
        finally:
            cur.close()
            self.release(instance_name, conn)

    def list_instances(self, env_filter: str = "prod", limit: int = 200) -> list:
        """
        Paginate ACI to get all Campaign instances.
        Mirrors the pagination pattern from aci.py.
        """
        headers = {
            "accept": "application/json",
            "content-accept": "application/json",
            "Authorization": "Bearer " + self._aci.access_token,
            "x-api-key": self._aci.client_id,
        }
        import requests
        url = self._aci.config_values["aci"] + "/campaign/instances"
        params = {"limit": limit, "property": [f"environment=={env_filter}"]}
        try:
            res = requests.get(url, headers=headers, params=params)
            res.raise_for_status()
            return [r["instance_name"] for r in res.json().get("results", [])]
        except Exception as e:
            print(f"[WARN] list_instances failed: {e}")
            return []


# ─────────────────────────────────────────────────────────────────────────────
# Method 2: SSH → camp-db-params → psql CLI
# Best for: running AskSQL centrally (Jarvis) against any app server
# Mirrors: rds_bloat_check.yml Ansible step exactly
#   shell: eval `camp-db-params -e`; python3 /tmp/rds_bloat_check/rds_bloat_check.py
# ─────────────────────────────────────────────────────────────────────────────

class SSHCampParamsConnection:
    """
    SSH to a Campaign app server, run camp-db-params to get DB credentials,
    then execute SQL via psql CLI (same mechanism as rds_bloat_check_utils).

    This matches EXACTLY what rds_bloat_check.yml does:
      shell: eval `camp-db-params -e`; python3 /tmp/rds_bloat_check/rds_bloat_check.py

    Usage:
      conn = SSHCampParamsConnection("client-mkt-prod1-1.campaign.adobe.com")
      result = conn.run_query('"SELECT * FROM pg_stat_activity LIMIT 5;"')
    """

    CAMP_PARAMS_CMD = "/usr/sbin/camp-db-params"
    DELIMITER = "~"

    def __init__(self, app_server_hostname: str, ssh_user: str = "neolane",
                 ssh_key: str = None):
        self.hostname = app_server_hostname
        self.ssh_user = ssh_user
        self.ssh_key = ssh_key
        self._creds = None   # cached after first SSH call
        self._host = None
        self._database = None

    def _ssh_cmd(self, remote_cmd: str) -> list:
        """Build SSH command list."""
        cmd = ["ssh", "-o", "StrictHostKeyChecking=no",
               "-o", "ConnectTimeout=10"]
        if self.ssh_key:
            cmd += ["-i", self.ssh_key]
        cmd += [f"{self.ssh_user}@{self.hostname}", remote_cmd]
        return cmd

    def _fetch_creds(self) -> dict:
        """
        SSH to app server and run camp-db-params.
        camp-db-params returns Python dict:
          {'dbname': 'neolane', 'host': 'xxx.rds.amazonaws.com',
           'password': 'xxx', 'user': 'neolane'}
        Matches the logic in rds_bloat_check_utils.Utils.is_db_env_set()
        """
        if self._creds:
            return self._creds

        result = run(
            self._ssh_cmd(self.CAMP_PARAMS_CMD),
            stdout=PIPE, stderr=PIPE,
            universal_newlines=True, timeout=20
        )
        if result.returncode != 0:
            raise RuntimeError(
                f"camp-db-params failed on {self.hostname}: {result.stderr.strip()}"
            )

        # camp-db-params output is a Python dict with single quotes
        raw = result.stdout.strip().replace("'", '"')
        self._creds = json.loads(raw)
        self._host = self._creds.get("host", self.hostname)
        self._database = self._creds.get("dbname", "neolane")
        return self._creds

    @property
    def host(self) -> str:
        if not self._host:
            self._fetch_creds()
        return self._host

    @property
    def database(self) -> str:
        if not self._database:
            self._fetch_creds()
        return self._database

    def run_query(self, sql_cmd: str) -> dict:
        """
        Execute SQL via SSH → psql CLI on the app server.
        sql_cmd must be double-quote wrapped (same contract as exec_sql()).

        Matches the rds_bloat_check.yml Ansible step:
          eval `camp-db-params -e`; psql -d <db> -U <user> -h <host> ...
        """
        creds = self._fetch_creds()

        psql_cmd = (
            f"psql -d {creds['dbname']} -U {creds['user']} "
            f"-h {creds['host']} -F '~' --no-align -c {sql_cmd} | grep -v row"
        )

        remote_cmd = f"eval $({self.CAMP_PARAMS_CMD} -e); {psql_cmd}"
        result = run(
            self._ssh_cmd(remote_cmd),
            stdout=PIPE, stderr=PIPE,
            universal_newlines=True, timeout=40
        )

        if result.returncode != 0 and not result.stdout.strip():
            return {"rows": [], "error": result.stderr.strip(),
                    "host": self._host, "database": self._database}

        raw_lines = [l for l in result.stdout.strip().split("\n") if l.strip()]
        if len(raw_lines) < 2:
            return {"rows": [], "error": None,
                    "host": self._host, "database": self._database}

        headers = [h.strip() for h in raw_lines[0].split(self.DELIMITER)]
        rows = []
        for line in raw_lines[1:]:
            vals = [v.strip() for v in line.split(self.DELIMITER)]
            if len(vals) == len(headers):
                rows.append(dict(zip(headers, vals)))

        return {"rows": rows, "error": None,
                "host": self._host, "database": self._database}


# ─────────────────────────────────────────────────────────────────────────────
# Method 3: Local camp-db-params (running ON the Campaign app server)
# Best for: running AskSQL directly on the Campaign host (same as rds_bloat_check.py)
# Mirrors: rds_bloat_check_utils.Utils exactly — zero changes needed
# ─────────────────────────────────────────────────────────────────────────────

class LocalCampParamsConnection:
    """
    Uses the existing rds_bloat_check_utils.Utils class directly.
    Zero additional code — this is the same connection method used by
    rds_bloat_check.py when it runs on the Campaign app server.

    Call path:
      Utils.is_db_env_set()  → runs camp-db-params, sets PGHOST/PGUSER etc.
      Utils.exec_sql(sql_cmd) → psql CLI with tilde delimiter
    """

    DELIMITER = "~"

    def __init__(self):
        if not UTILS_AVAILABLE:
            raise ImportError(
                "rds_bloat_check_utils.py not found. "
                "This method only works on a Campaign app server."
            )
        self._utils = Utils()
        if not self._utils.is_db_env_set():
            raise RuntimeError(
                "camp-db-params not available. "
                "This method requires the Campaign app server environment."
            )

    @property
    def host(self) -> str:
        return self._utils.my_pg_host or os.getenv("PGHOST", "unknown")

    @property
    def database(self) -> str:
        return self._utils.my_pg_database or os.getenv("PGDATABASE", "unknown")

    def run_query(self, sql_cmd: str) -> dict:
        """
        Delegates directly to Utils.exec_sql().
        sql_cmd must be double-quote wrapped (same contract as all templates).
        """
        raw = self._utils.exec_sql(sql_cmd)

        if not raw or len(raw) < 2:
            return {"rows": [], "error": None, "host": self.host, "database": self.database}

        headers = [h.strip() for h in raw[0].split(self.DELIMITER)]
        rows = []
        for line in raw[1:]:
            if line.strip():
                vals = [v.strip() for v in line.split(self.DELIMITER)]
                if len(vals) == len(headers):
                    rows.append(dict(zip(headers, vals)))

        return {"rows": rows, "error": None, "host": self.host, "database": self.database}


# ─────────────────────────────────────────────────────────────────────────────
# ConnectionRouter — auto-selects the right method
# ─────────────────────────────────────────────────────────────────────────────

class ConnectionRouter:
    """
    Single entry point. Auto-selects the best connection method based on
    what's available in the environment.

    Priority:
      1. If running ON a Campaign app server → LocalCampParamsConnection
      2. If app_server hostname provided → SSHCampParamsConnection
      3. If instance_name provided + ACI/Vault available → ACIVaultConnection
      4. Mock mode (for testing without any DB)
    """

    def __init__(self, env: str = "prod", mock: bool = False):
        self.env = env
        self.mock = mock
        self._aci_vault = None
        self._local = None
        self._ssh_cache = {}   # hostname → SSHCampParamsConnection

    def get_for_instance(self, instance_name: str) -> "ConnectionRouter._Proxy":
        """Get a proxy that runs queries against a named Campaign instance."""
        return self._Proxy(self, instance_name=instance_name)

    def get_for_host(self, app_server_host: str,
                     ssh_user: str = "neolane", ssh_key: str = None) -> "ConnectionRouter._Proxy":
        """Get a proxy that connects via SSH to an app server hostname."""
        return self._Proxy(self, app_server_host=app_server_host,
                           ssh_user=ssh_user, ssh_key=ssh_key)

    def get_local(self) -> "ConnectionRouter._Proxy":
        """Get a proxy using local camp-db-params (on Campaign app server)."""
        return self._Proxy(self, local=True)

    def _run_via_aci_vault(self, instance_name: str, sql: str) -> dict:
        if not self._aci_vault:
            self._aci_vault = ACIVaultConnection(self.env)
        return self._aci_vault.run_query(instance_name, sql)

    def _run_via_ssh(self, hostname: str, sql: str,
                     ssh_user: str = "neolane", ssh_key: str = None) -> dict:
        key = f"{ssh_user}@{hostname}"
        if key not in self._ssh_cache:
            self._ssh_cache[key] = SSHCampParamsConnection(hostname, ssh_user, ssh_key)
        return self._ssh_cache[key].run_query(sql)

    def _run_local(self, sql: str) -> dict:
        if not self._local:
            self._local = LocalCampParamsConnection()
        return self._local.run_query(sql)

    def _run_mock(self, sql: str) -> dict:
        """Realistic mock data for testing without any Campaign DB."""
        sql_lower = sql.lower()
        if "pg_stat_activity" in sql_lower:
            rows = [{"pid": "12345", "hhmm_running": "00:02:22",
                     "state": "active", "query_preview": "SELECT count(*) FROM nmsrecipient..."}]
        elif "pg_database" in sql_lower:
            rows = [{"database": "neolane", "size": "284 GB"}]
        elif "nmsdelivery" in sql_lower:
            rows = [{"ideliveryid": "9001", "label": "Test Campaign",
                     "state": "In Progress", "tosend": "50000", "success": "42000"}]
        elif "xtkworkflow" in sql_lower:
            rows = [{"sinternalname": "WKF001", "status": "Paused",
                     "iworkflowid": "12345", "tslaststart": "2025-04-01 02:00:00"}]
        elif "nmsrtevent" in sql_lower:
            rows = [{"total_sms": "3623", "sms_min": "00:00:00",
                     "sms_max": "00:00:43", "sms_avg": "00:00:03.8"}]
        elif "xtkoption" in sql_lower:
            rows = [{"sname": "NmsCleanup_BroadLogPurgeDelay",
                     "retention": "15552000(180 Days)"}]
        else:
            rows = [{"result": "mock query executed", "sql": sql[:60]}]
        return {"rows": rows, "error": None,
                "host": "mock-rds.campaign.adobe.com", "database": "neolane_mock"}

    class _Proxy:
        """Thin proxy so call sites just do proxy.run_query(sql)."""
        def __init__(self, router, instance_name=None, app_server_host=None,
                     ssh_user="neolane", ssh_key=None, local=False):
            self._router = router
            self._instance_name = instance_name
            self._app_server_host = app_server_host
            self._ssh_user = ssh_user
            self._ssh_key = ssh_key
            self._local = local

        @property
        def host(self) -> str:
            if self._app_server_host:
                key = f"{self._ssh_user}@{self._app_server_host}"
                conn = self._router._ssh_cache.get(key)
                return conn.host if conn else self._app_server_host
            if self._local and self._router._local:
                return self._router._local.host
            return self._instance_name or "unknown"

        @property
        def database(self) -> str:
            if self._local and self._router._local:
                return self._router._local.database
            return "neolane"

        def run_query(self, sql: str) -> dict:
            if self._router.mock:
                return self._router._run_mock(sql)
            if self._local:
                return self._router._run_local(sql)
            if self._app_server_host:
                return self._router._run_via_ssh(
                    self._app_server_host, sql, self._ssh_user, self._ssh_key)
            if self._instance_name:
                return self._router._run_via_aci_vault(self._instance_name, sql)
            raise RuntimeError("No connection target specified.")
