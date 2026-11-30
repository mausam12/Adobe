"""
Cerebro / Jarvis Project
File: asksql_aci_vault.py
Description: ACI + Vault connection layer for AskSQL agent.

CONFIRMED facts from your environment:

  Vault path:  secret/campaign/techops-secrets/mdp/provisioning/tenant/{tenant}/{secret}
  Tenant:      instance_name.replace("_","-").split("-")[0]  (vault.sh awk logic)
  Secret name: DASH version  (kma-mid-prod1, not kma_mid_prod1)

  Password keys tried in order:
    'postgres'  -> sjab-mkt-prod8 type
    'db_user'   -> kma-mid-prod1, aswatson-rt-prod7 type

  Username: database_username from ACI db_cfg
    Confirmed from config-*.xml: login="aswatsonrtprod7:aswatsonrtprod7"
    Format is dbname:username — username == database_username from ACI

  ACI truncates names: aswatso_rt_prod7 (ACI) vs aswatson-rt-prod7 (Vault/RDS)
  Fix: derive Vault path from BOTH ACI name AND RDS hostname prefix
"""

import os
import sys
import requests

_HERE         = os.path.dirname(os.path.abspath(__file__))
_PROJECT_ROOT = os.path.dirname(_HERE)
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
    import psycopg2
    import psycopg2.pool
    PSYCOPG2_AVAILABLE = True
except ImportError:
    PSYCOPG2_AVAILABLE = False


# ─────────────────────────────────────────────────────────────────────────────
# Helpers — each defined exactly once
# ─────────────────────────────────────────────────────────────────────────────

def _vault_paths(instance_name, rds_host=""):
    """
    Generate Vault path candidates in priority order.

    Confirmed vault.sh logic:
      b=`echo $1 | awk -F"-" '{print $1}'`
      vault read secret/.../tenant/$b/<instance>

    Applies to underscore ACI names by replacing _ with - first.
    Also derives paths from RDS hostname to fix ACI name truncation.
    """
    aci_dash   = instance_name.replace("_", "-")   # aswatso-rt-prod7
    aci_tenant = aci_dash.split("-")[0]             # aswatso

    rds_instance = rds_host.split(".")[0] if rds_host else ""     # aswatson-rt-prod7
    rds_tenant   = rds_instance.split("-")[0] if rds_instance else ""  # aswatson

    base  = "secret/campaign/techops-secrets/mdp/provisioning/tenant"
    paths = []
    seen  = set()

    def add(tenant, secret):
        p = "%s/%s/%s" % (base, tenant, secret)
        if p not in seen:
            seen.add(p)
            paths.append(p)

    # ACI-derived (correct for most instances)
    add(aci_tenant, aci_dash)        # tenant/kma/kma-mid-prod1  <- primary
    add(aci_tenant, instance_name)   # tenant/kma/kma_mid_prod1

    # RDS-derived (fixes ACI truncation: aswatso -> aswatson)
    if rds_tenant and rds_tenant != aci_tenant:
        add(rds_tenant, rds_instance)   # tenant/aswatson/aswatson-rt-prod7  <- truncation fix
        add(rds_tenant, aci_dash)
        add(rds_tenant, instance_name)

    # Cross: RDS instance under ACI tenant
    if rds_instance and rds_instance != aci_dash:
        add(aci_tenant, rds_instance)

    # Tool path fallbacks
    for s in [aci_dash, instance_name]:
        p = "secret/campaign/techops-secrets/tools/techops-tools/db/%s" % s
        if p not in seen:
            seen.add(p)
            paths.append(p)

    return paths


def _db_password(data):
    """Extract neolane DB password. Tries all confirmed key names."""
    return (
        data.get("postgres") or       # sjab-mkt-prod8 type
        data.get("db_user") or        # kma, aswatson type
        data.get("password") or
        data.get("dbpass") or
        data.get("dbpassword") or
        data.get("postgres_master") or
        ""
    )


def _db_username(data, aci_db_username=""):
    """
    Get PostgreSQL username.
    Confirmed from config-*.xml: login="dbname:username"
    username == database_username from ACI db_cfg
    """
    return (
        aci_db_username or           # ACI database_username (primary)
        data.get("username") or
        data.get("user") or
        data.get("dbuser") or
        "neolane"
    )


# ─────────────────────────────────────────────────────────────────────────────
# Campaign DB connection proxy
# ─────────────────────────────────────────────────────────────────────────────

class CampaignDBProxy:
    """Read-only psycopg2 connection to one Campaign RDS instance."""

    def __init__(self, instance_name, rds_host, rds_port,
                 dbname, username, password, region=""):
        self.instance_name = instance_name
        self._host     = rds_host
        self._port     = int(rds_port or 5432)
        self._dbname   = dbname
        self._username = username
        self._password = password
        self._region   = region
        self._pool     = None

    @property
    def host(self):     return self._host
    @property
    def database(self): return self._dbname

    def _get_pool(self):
        if not self._pool:
            if not PSYCOPG2_AVAILABLE:
                raise ImportError("pip install psycopg2-binary --break-system-packages")
            self._pool = psycopg2.pool.SimpleConnectionPool(
                minconn=1, maxconn=3,
                host=self._host, port=self._port,
                dbname=self._dbname, user=self._username, password=self._password,
                sslmode="require", connect_timeout=15,
                options="-c default_transaction_read_only=on -c statement_timeout=30000"
            )
        return self._pool

    def run_query(self, sql_cmd):
        sql  = sql_cmd.strip().strip('"').strip()
        pool = self._get_pool()
        conn = pool.getconn()
        try:
            conn.set_session(readonly=True, autocommit=True)
            cur  = conn.cursor()
            cur.execute(sql)
            cols = [d[0] for d in cur.description]
            rows = [dict(zip(cols, row)) for row in cur.fetchall()]
            cur.close()
            return {"rows": rows, "error": None,
                    "host": self._host, "database": self._dbname}
        except psycopg2.Error as e:
            return {"rows": [], "error": str(e.pgerror or e),
                    "host": self._host, "database": self._dbname}
        except Exception as e:
            return {"rows": [], "error": str(e),
                    "host": self._host, "database": self._dbname}
        finally:
            pool.putconn(conn)

    def ping(self):
        result = self.run_query(
            "SELECT version(), current_database(), "
            "pg_size_pretty(pg_database_size(current_database()))"
        )
        if result["error"]:
            return {"ok": False, "instance": self.instance_name,
                    "host": self._host, "error": result["error"]}
        vals = list(result["rows"][0].values())
        return {"ok": True, "instance": self.instance_name,
                "host": self._host, "database": self._dbname,
                "region": self._region,
                "pg_version": vals[0].split(",")[0].strip(),
                "db_size": vals[2]}

    def close(self):
        if self._pool:
            try: self._pool.closeall()
            except: pass


# ─────────────────────────────────────────────────────────────────────────────
# Main resolver
# ─────────────────────────────────────────────────────────────────────────────

class AskSQLAciVault:
    """Resolves Campaign instances via ACI + Vault."""

    def __init__(self, env="prod"):
        if not VAULT_AVAILABLE:
            raise ImportError("vault.py not found in: %s" % _PROJECT_ROOT)
        if not ACI_AVAILABLE:
            raise ImportError(
                "aci.py not found in: %s\n"
                "Set: export CONF_PATH=/path/to/campaign-ops/conf" % _PROJECT_ROOT
            )
        self.env = env
        print("[Vault] Initializing token...")
        self._vlib        = Vault()
        self._vault_token = self._vlib.validate_vault_token()
        print("[Vault] Token ready: %s...%s" % (
            self._vault_token[:8], self._vault_token[-4:]))
        print("[ACI]   Initializing (env=%s)..." % env)
        self._aci     = Aci(env)
        self._proxies = {}
        print("[ACI]   Ready")

    def _fetch_vault_creds(self, instance_name, rds_host="", aci_db_username=""):
        paths = _vault_paths(instance_name, rds_host)
        print("[Vault] Trying %d path(s):" % len(paths))
        for p in paths:
            print("[Vault]   %s" % p)

        tried = []
        for path in paths:
            tried.append(path)
            resp = self._vlib.read_vault_creds(self._vault_token, path)

            if resp.status_code == 200:
                data     = resp.json().get("data", {})
                password = _db_password(data)
                username = _db_username(data, aci_db_username)

                if not password:
                    print("[Vault] Found %s — no DB password key" % path)
                    print("        Keys: %s" % list(data.keys()))
                    print("        (no postgres/db_user key — SSH tunnel needed)")
                    continue

                pw_key = next(
                    (k for k in ["postgres","db_user","password","dbpass",
                                  "dbpassword","postgres_master"] if data.get(k)),
                    "?"
                )
                print("[Vault] FOUND: %s" % path)
                print("[Vault]   keys    : %s" % list(data.keys()))
                print("[Vault]   username: %s" % username)
                print("[Vault]   password: ******** (key='%s')" % pw_key)
                return {"username": username, "password": password, "vault_path": path}

            elif resp.status_code == 403:
                print("[Vault] 403: %s" % path)
            elif resp.status_code == 404:
                pass
            else:
                print("[Vault] HTTP %d: %s" % (resp.status_code, path))

        raise RuntimeError(
            "No DB password in Vault for '%s'\n"
            "Paths tried:\n%s\n"
            "Debug: python3 readVault.py -r %s" % (
                instance_name,
                "\n".join("  " + p for p in tried),
                instance_name.replace("_", "-")
            )
        )

    def _resolve_from_aci(self, instance_name):
        instance = self._aci.get_details_by_instance_name(instance_name)
        if not instance:
            raise ValueError(
                "Instance '%s' not found in ACI (env=%s)" % (instance_name, self.env)
            )

        iid    = instance.get("instance_id") or instance.get("id", "")
        db_cfg = self._aci.get_raw_db_configs(iid)
        db_eng = self._aci.get_raw_db_engines(iid)

        print("[ACI]   instance_id = %s" % iid)
        print("[ACI]   db_cfg keys: %s" % list(db_cfg.keys()))

        host = (db_cfg.get("database_server") or
                db_cfg.get("host") or db_cfg.get("endpoint") or
                db_eng.get("database_server") or db_eng.get("endpoint") or "")

        dbname   = db_cfg.get("database_name") or db_cfg.get("dbname") or instance_name
        username = db_cfg.get("database_username") or ""
        region   = (db_eng.get("database_region") or db_eng.get("cloud_resource_region") or
                    instance.get("region") or "us-east-1")

        if not host:
            raise ValueError(
                "No RDS host for '%s'. db_cfg keys: %s\n"
                "Run: python3 aci_debug.py %s" % (
                    instance_name, list(db_cfg.keys()), instance_name)
            )

        print("[ACI]   host     = %s" % host)
        print("[ACI]   dbname   = %s" % dbname)
        print("[ACI]   username = %s" % username)
        print("[ACI]   region   = %s" % region)

        return {"instance_id": iid, "host": host, "dbname": dbname,
                "username": username, "port": 5432, "region": region}

    def get_connection(self, instance_name):
        if instance_name in self._proxies:
            return self._proxies[instance_name]

        print("\n[ACI]   Resolving '%s'..." % instance_name)
        aci = self._resolve_from_aci(instance_name)

        print("\n[Vault] Fetching credentials for '%s'..." % instance_name)
        creds = self._fetch_vault_creds(
            instance_name,
            rds_host=aci["host"],
            aci_db_username=aci["username"]
        )

        print("\n[Connect] %s" % instance_name)
        print("  host   : %s" % aci["host"])
        print("  dbname : %s" % aci["dbname"])
        print("  user   : %s" % creds["username"])
        print("  ssl    : require / read-only")

        proxy = CampaignDBProxy(
            instance_name=instance_name,
            rds_host=aci["host"], rds_port=aci["port"],
            dbname=aci["dbname"], username=creds["username"],
            password=creds["password"], region=aci["region"]
        )
        self._proxies[instance_name] = proxy
        return proxy

    def get_all_connections(self, instance_names):
        result = {}
        for name in instance_names:
            try:
                result[name] = self.get_connection(name)
            except Exception as e:
                print("[WARN] Skipping '%s': %s" % (name, e))
        return result

    def ping_all(self, instance_names):
        print("\n%-35s %-48s %-10s %s" % ("Instance", "Host", "Size", "Status"))
        print("-" * 106)
        results = []
        for name in instance_names:
            try:
                conn = self.get_connection(name)
                r    = conn.ping()
            except Exception as e:
                r = {"ok": False, "instance": name, "host": "?", "error": str(e)}
            ok     = r["ok"]
            status = ("\033[92m" + ("OK " + r.get("pg_version",""))[:30] + "\033[0m"
                      if ok else
                      "\033[91m" + str(r.get("error",""))[:45] + "\033[0m")
            print("%-35s %-48s %-10s %s" % (
                r["instance"], r.get("host","?"), r.get("db_size",""), status))
            results.append(r)
        ok_count = sum(1 for r in results if r["ok"])
        print("\n%d/%d instances reachable\n" % (ok_count, len(results)))
        return results

    def list_all_instances(self, limit=500):
        headers = {
            "accept": "application/json",
            "Authorization": "Bearer " + self._aci.access_token,
            "x-api-key": self._aci.client_id,
        }
        try:
            resp = requests.get(
                self._aci.config_values["aci"] + "/campaign/instances",
                headers=headers, params={"limit": limit}
            )
            resp.raise_for_status()
            names = [r["instance_name"] for r in resp.json().get("results", [])
                     if r.get("instance_name")]
            print("[ACI] Found %d instances (env=%s)" % (len(names), self.env))
            return names
        except Exception as e:
            print("[WARN] list_all_instances failed: %s" % e)
            return []
