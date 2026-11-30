"""
Cerebro / Jarvis Project
File: vault_connect_test.py
Description: Step-by-step Vault connection test using your actual credentials.
             Tests: Token fetch → Vault read → ACI → DB credentials → RDS connect

Run: python3 vault_connect_test.py
"""

import os
import sys
import json
import requests

# ── Set your Vault credentials here ──────────────────────────────────────────
os.environ["VAULT_ADDR"]               = "https://vault-amer.adobe.net"
os.environ["VAULT_APP_ROLE_ID"]        = "e6a0ff4d-89f3-1278-4020-b15f34b9eaa6"
os.environ["VAULT_APP_ROLE_SECRET_ID"] = "9bb97b10-aede-9a94-92ee-bc91d2502a94"
os.environ["VAULT_TOKEN"]              = "dummy"   # vault.py will replace this
# ─────────────────────────────────────────────────────────────────────────────

# Add project root so vault.py, aci.py are importable
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJECT_ROOT)
sys.path.insert(0, "/mnt/project")  # fallback

GREEN = "\033[92m"; RED = "\033[91m"; YELLOW = "\033[93m"
BOLD = "\033[1m"; DIM = "\033[2m"; RESET = "\033[0m"

def ok(msg):  print(f"  {GREEN}✓{RESET} {msg}")
def fail(msg): print(f"  {RED}✗{RESET} {msg}")
def info(msg): print(f"  {DIM}→{RESET} {msg}")
def section(title): print(f"\n{BOLD}{'─'*55}\n  {title}\n{'─'*55}{RESET}")


# ─────────────────────────────────────────────────────────────────────────────
# STEP 1: Get Vault token via AppRole
# Calls: POST /v1/auth/approle/login
# Source: vault.py → get_vault_token()
# ─────────────────────────────────────────────────────────────────────────────
section("Step 1 — Fetch Vault token via AppRole")

vault_addr   = os.environ["VAULT_ADDR"]
role_id      = os.environ["VAULT_APP_ROLE_ID"]
secret_id    = os.environ["VAULT_APP_ROLE_SECRET_ID"]

info(f"POST {vault_addr}/v1/auth/approle/login")
info(f"role_id     = {role_id}")
info(f"secret_id   = {secret_id[:8]}...{secret_id[-4:]}")

try:
    resp = requests.post(
        f"{vault_addr}/v1/auth/approle/login",
        data={"role_id": role_id, "secret_id": secret_id},
        timeout=15
    )
    if resp.status_code == 200:
        vault_token = resp.json()["auth"]["client_token"]
        token_ttl   = resp.json()["auth"].get("lease_duration", "?")
        os.environ["VAULT_TOKEN"] = vault_token
        ok(f"Token obtained (TTL: {token_ttl}s)")
        info(f"Token: {vault_token[:12]}...{vault_token[-4:]}")
    else:
        fail(f"AppRole login failed: HTTP {resp.status_code}")
        print(f"  Response: {resp.text[:300]}")
        sys.exit(1)
except Exception as e:
    fail(f"Network error: {e}")
    sys.exit(1)


# ─────────────────────────────────────────────────────────────────────────────
# STEP 2: Use vault.py validate_vault_token() — same as every other script
# ─────────────────────────────────────────────────────────────────────────────
section("Step 2 — Verify via vault.py (same as Jarvisdb, aws.py, etc.)")

try:
    from vault import Vault
    vlib  = Vault()
    token = vlib.validate_vault_token()
    ok(f"vault.validate_vault_token() succeeded")
    info(f"Token: {token[:12]}...{token[-4:]}")
except ImportError:
    fail("vault.py not found — check PROJECT_ROOT path above")
    sys.exit(1)
except Exception as e:
    fail(f"validate_vault_token() failed: {e}")
    sys.exit(1)


# ─────────────────────────────────────────────────────────────────────────────
# STEP 3: Explore Vault — list what's accessible at the base path
# Source: readVault.py pattern — list_vault_creds()
# ─────────────────────────────────────────────────────────────────────────────
section("Step 3 — Explore Vault paths (list what AppRole can access)")

BASE_PATHS_TO_TRY = [
    "secret/campaign/techops-secrets/tools/techops-tools",
    "secret/campaign/techops-secrets/mdp/provisioning/tenant",
    "secret/campaign/techops-secrets",
]

accessible_base = None
for path in BASE_PATHS_TO_TRY:
    r = vlib.list_vault_creds(token, path)
    if r.status_code == 200:
        keys = r.json().get("data", {}).get("keys", [])
        ok(f"Can LIST: {path}")
        info(f"Keys found: {keys[:10]}")
        accessible_base = path
        break
    elif r.status_code == 403:
        info(f"No access: {path}")
    elif r.status_code == 404:
        info(f"Not found: {path}")
    else:
        info(f"HTTP {r.status_code}: {path}")

if not accessible_base:
    print(f"\n{YELLOW}  Could not list any base path.")
    print(f"  The AppRole may only have read access (not list).")
    print(f"  That's OK — continuing with known paths.{RESET}")


# ─────────────────────────────────────────────────────────────────────────────
# STEP 4: Read a known Vault secret — NewRelic key (used in getVaultToken.py)
# This proves read access works
# ─────────────────────────────────────────────────────────────────────────────
section("Step 4 — Read a known Vault secret (verify read access)")

KNOWN_PATHS_TO_TEST = [
    "secret/campaign/techops-secrets/tools/techops-tools/newrelic",
    "secret/campaign/techops-secrets/tools/techops-tools/jarvisdb",
    "secret/campaign/techops-secrets/tools/techops-tools/cerebro/cerebro-prod-api",
]

read_works = False
for path in KNOWN_PATHS_TO_TEST:
    r = vlib.read_vault_creds(token, path)
    if r.status_code == 200:
        data = r.json().get("data", {})
        keys = list(data.keys())
        ok(f"READ success: {path}")
        info(f"Keys in secret: {keys}")
        read_works = True
        break
    elif r.status_code == 403:
        info(f"No access: {path}")
    elif r.status_code == 404:
        info(f"Not found: {path}")
    else:
        info(f"HTTP {r.status_code}: {path}")

if not read_works:
    print(f"\n{YELLOW}  Could not read any test secret.")
    print(f"  AppRole may have limited scope. Try listing paths the role can access.{RESET}")


# ─────────────────────────────────────────────────────────────────────────────
# STEP 5: Find DB credentials for a Campaign instance
# Pattern from readVault.py:
#   path = secret/campaign/techops-secrets/mdp/provisioning/tenant/<tenant>/<instance>
# ─────────────────────────────────────────────────────────────────────────────
section("Step 5 — Find DB credentials path (enter your instance name)")

INSTANCE_NAME = input(
    f"  Enter a Campaign instance name to test (e.g. client-mkt-prod): "
).strip()

if not INSTANCE_NAME:
    print(f"  {YELLOW}Skipping DB credential test (no instance entered){RESET}")
    INSTANCE_NAME = None

if INSTANCE_NAME:
    tenant = INSTANCE_NAME.split("-")[0]

    # Try all known path patterns from your codebase
    DB_CRED_PATHS = [
        f"secret/campaign/techops-secrets/mdp/provisioning/tenant/{tenant}/{INSTANCE_NAME}",
        f"secret/campaign/techops-secrets/tools/techops-tools/db/{INSTANCE_NAME}",
        f"secret/campaign/techops-secrets/tools/techops-tools/db/{tenant}/{INSTANCE_NAME}",
        f"secret/campaign/techops-secrets/mdp/provisioning/{INSTANCE_NAME}",
    ]

    db_creds = None
    for path in DB_CRED_PATHS:
        r = vlib.read_vault_creds(token, path)
        if r.status_code == 200:
            data = r.json().get("data", {})
            ok(f"DB creds found at: {path}")
            info(f"Keys: {list(data.keys())}")

            # Your confirmed Vault key structure:
            #   postgres        → neolane DB user password  ← USE THIS
            #   postgres_master → master password
            #   admin, internal, tracking → other passwords
            password = (data.get("postgres") or      # confirmed key
                        data.get("password") or
                        data.get("dbpass") or
                        data.get("postgres_master") or "")
            username = data.get("username") or data.get("user") or "neolane"
            host     = data.get("host") or data.get("dbhost") or data.get("endpoint") or ""
            dbname   = data.get("dbname") or data.get("database") or ""

            ok(f"Secret found at: {path}")
            info(f"All keys: {list(data.keys())}")

            if password:
                ok(f"Password key : 'postgres' → {'*' * 8}")
                ok(f"Username     : {username} (neolane — default for Campaign)")
                if host:
                    ok(f"Host in Vault: {host}")
                else:
                    info(f"No host in Vault (expected — host comes from ACI)")
                db_creds = {
                    "host": host, "dbname": dbname,
                    "user": username, "password": password,
                    "vault_path": path
                }
            else:
                fail(f"No password found. Keys present: {list(data.keys())}")
                info(f"Expected 'postgres' key based on your Vault structure")
            break
        elif r.status_code == 403:
            info(f"No access: {path}")
        elif r.status_code == 404:
            info(f"Not found: {path}")
        else:
            info(f"HTTP {r.status_code}: {path}")

    if not db_creds:
        print(f"\n{YELLOW}  DB credentials not found via known paths.")
        print(f"  Try running: python3 readVault.py -r {INSTANCE_NAME}")
        print(f"  That shows the exact path your AppRole can access.{RESET}")


# ─────────────────────────────────────────────────────────────────────────────
# STEP 6: Fetch RDS host from ACI, then test PostgreSQL connection
# ─────────────────────────────────────────────────────────────────────────────
if INSTANCE_NAME and db_creds:
    section("Step 6 — Fetch RDS host from ACI + test PostgreSQL connection")

    # ── 6a: Get RDS host from ACI ─────────────────────────────────────────────
    rds_host = db_creds.get("host", "")   # Vault host (usually empty)
    rds_dbname = db_creds.get("dbname", "")

    if not rds_host:
        info("Host not in Vault — fetching from ACI...")
        try:
            from aci import Aci
            aci = Aci("prod")
            instance = aci.get_details_by_instance_name(INSTANCE_NAME)
            if instance:
                iid = instance.get("instance_id") or instance.get("id", "")
                ok(f"ACI instance found: instance_id={iid}")

                db_cfg = aci.get_raw_db_configs(iid)
                db_eng = aci.get_raw_db_engines(iid)
                appservers = aci.get_appservers_by_id(iid)

                info(f"db_cfg keys   : {list(db_cfg.keys())}")
                info(f"db_eng keys   : {list(db_eng.keys())}")
                info(f"appservers    : {len(appservers)} found")
                if appservers:
                    info(f"appserver keys: {list(appservers[0].keys())}")

                # Search every field for an RDS hostname
                HOST_FIELDS = ["host","endpoint","rds_endpoint","db_host","rds_host",
                               "hostname","address","dns_name","db_endpoint","connection_endpoint"]
                for source_name, source in [("db_cfg",db_cfg),("db_eng",db_eng),("instance",instance)]:
                    for f in HOST_FIELDS:
                        v = source.get(f,"")
                        if v and ("rds.amazonaws.com" in str(v) or "." in str(v) and len(str(v)) > 10):
                            rds_host = v
                            ok(f"RDS host found in {source_name}['{f}'] = {rds_host}")
                            break
                    if rds_host:
                        break

                # Also scan all values for anything that looks like an RDS endpoint
                if not rds_host:
                    for source_name, source in [("db_cfg",db_cfg),("db_eng",db_eng)]:
                        for k,v in source.items():
                            if isinstance(v,str) and "rds.amazonaws.com" in v:
                                rds_host = v
                                ok(f"RDS host found in {source_name}['{k}'] = {rds_host}")
                                break

                if not rds_host:
                    fail("ACI returned no RDS host. Full db_cfg response:")
                    print(f"  db_cfg: {db_cfg}")
                    print(f"  db_eng: {db_eng}")
                    print(f"\n  Run: python3 aci_debug.py {INSTANCE_NAME}")
                    print(f"  to see the full raw ACI response and find the host field.")

                if not rds_dbname:
                    rds_dbname = (db_cfg.get("dbname") or db_cfg.get("database_name") or
                                  db_cfg.get("db_name") or INSTANCE_NAME)
                    info(f"dbname: {rds_dbname}")
            else:
                fail(f"Instance '{INSTANCE_NAME}' not found in ACI")
        except ImportError:
            fail("aci.py not importable — check CONF_PATH is set")
        except Exception as e:
            fail(f"ACI lookup failed: {e}")

    # ── 6b: Connect to PostgreSQL ─────────────────────────────────────────────
    if rds_host:
        try:
            import psycopg2
            info(f"Connecting to {rds_host}/{rds_dbname} as {db_creds['user']}...")
            conn = psycopg2.connect(
                host=rds_host,
                port=5432,
                dbname=rds_dbname or "neolane",
                user=db_creds["user"],
                password=db_creds["password"],
                sslmode="require",
                connect_timeout=15,
                options="-c default_transaction_read_only=on -c statement_timeout=30000"
            )
            conn.set_session(readonly=True, autocommit=True)
            cur = conn.cursor()
            cur.execute(
                "SELECT version(), current_database(), "
                "pg_size_pretty(pg_database_size(current_database()))"
            )
            row = cur.fetchone()
            ok(f"Connected successfully!")
            ok(f"PG version : {row[0].split(',')[0].strip()}")
            ok(f"Database   : {row[1]}")
            ok(f"DB size    : {row[2]}")
            cur.execute("SELECT count(*) FROM pg_stat_activity WHERE state != 'idle'")
            active = cur.fetchone()[0]
            ok(f"Active queries: {active}")
            cur.close()
            conn.close()
        except ImportError:
            fail("psycopg2 not installed")
            print("  Fix: pip install psycopg2-binary --break-system-packages")
        except Exception as e:
            fail(f"Connection failed: {e}")
            print(f"\n  If blocked by Security Group, use an SSH tunnel:")
            print(f"  python3 asksql_local_test.py \\")
            print(f"      --tunnel-host <campaign-app-server-hostname> \\")
            print(f"      --instance {INSTANCE_NAME} --ping-only")
    else:
        print(f"\n  {YELLOW}Skipping connection test — no RDS host found.")
        print(f"  Run: python3 aci_debug.py {INSTANCE_NAME}")
        print(f"  to inspect all ACI fields and find the correct host field.{RESET}")


# ─────────────────────────────────────────────────────────────────────────────
# SUMMARY
# ─────────────────────────────────────────────────────────────────────────────
section("Summary — env vars to set before running AskSQL")

print(f"""
  Add these to your shell profile (~/.zshrc or ~/.bashrc):

  export VAULT_ADDR="{vault_addr}"
  export VAULT_APP_ROLE_ID="{role_id}"
  export VAULT_APP_ROLE_SECRET_ID="{secret_id}"
  export VAULT_TOKEN="dummy"   # auto-replaced by vault.py on first run
  export CONF_PATH="/path/to/campaign-ops/conf"   # needed for ims.py → aci.py

  Then run AskSQL:
  cd campaign-ops/asksql
  python3 asksql_local_test.py --list-instances
  python3 asksql_local_test.py --instance {INSTANCE_NAME or 'client-mkt-prod'} --ping-only
  python3 asksql_local_test.py --instance {INSTANCE_NAME or 'client-mkt-prod'} --interactive
""")
