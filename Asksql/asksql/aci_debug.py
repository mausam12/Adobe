"""
File: aci_debug.py
Purpose: Debug what ACI actually returns for an instance.
         Run this to find the real field names for host/dbname.

Usage:
  python3 aci_debug.py jamsatestv8_mkt_stage1
"""

import os, sys, json

# Resolve paths so vault.py and aci.py are always importable
# Works whether run as: python3 aci_debug.py  OR  python3 asksql/aci_debug.py
_HERE         = os.path.dirname(os.path.abspath(__file__))  # campaign-ops/asksql/
_PROJECT_ROOT = os.path.dirname(_HERE)                       # campaign-ops/
_CWD          = os.getcwd()                                  # wherever you ran from

for p in [_PROJECT_ROOT, _CWD, _HERE]:
    if p not in sys.path:
        sys.path.insert(0, p)

os.environ.setdefault("VAULT_ADDR",               "https://vault-amer.adobe.net")
os.environ.setdefault("VAULT_APP_ROLE_ID",        "e6a0ff4d-89f3-1278-4020-b15f34b9eaa6")
os.environ.setdefault("VAULT_APP_ROLE_SECRET_ID", "9bb97b10-aede-9a94-92ee-bc91d2502a94")
os.environ.setdefault("VAULT_TOKEN",              "dummy")

from vault import Vault
from aci import Aci

INSTANCE = sys.argv[1] if len(sys.argv) > 1 else "jamsatestv8_mkt_stage1"

print(f"\nDebugging ACI for instance: {INSTANCE}\n{'='*60}")

vlib  = Vault()
token = vlib.validate_vault_token()
print(f"Vault token: OK ({token[:12]}...)\n")

aci = Aci("prod")

# ── Step 1: get_details_by_instance_name ─────────────────────────────────────
print("─"*60)
print("1. get_details_by_instance_name()")
instance = aci.get_details_by_instance_name(INSTANCE)
if not instance:
    print("  ERROR: Instance not found in ACI")
    sys.exit(1)
print(f"  All keys: {list(instance.keys())}")
print(f"  Full response:")
print(json.dumps(instance, indent=4, default=str))

iid = instance.get("instance_id") or instance.get("id")
print(f"\n  instance_id = {iid}")

# ── Step 2: get_raw_db_configs ────────────────────────────────────────────────
print("\n" + "─"*60)
print(f"2. get_raw_db_configs({iid})")
db_cfg = aci.get_raw_db_configs(iid)
print(f"  Keys: {list(db_cfg.keys())}")
print(f"  Full response:")
print(json.dumps(db_cfg, indent=4, default=str))

# ── Step 3: get_raw_db_engines ────────────────────────────────────────────────
print("\n" + "─"*60)
print(f"3. get_raw_db_engines({iid})")
db_eng = aci.get_raw_db_engines(iid)
print(f"  Keys: {list(db_eng.keys())}")
print(f"  Full response:")
print(json.dumps(db_eng, indent=4, default=str))

# ── Step 4: get_appservers_by_id ──────────────────────────────────────────────
print("\n" + "─"*60)
print(f"4. get_appservers_by_id({iid})")
appservers = aci.get_appservers_by_id(iid)
print(f"  Count: {len(appservers)}")
for i, a in enumerate(appservers[:3]):
    print(f"  Appserver [{i}] keys: {list(a.keys())}")
    print(json.dumps(a, indent=4, default=str))

# ── Step 5: get_xtk_options_by_id ─────────────────────────────────────────────
print("\n" + "─"*60)
print(f"5. get_xtk_options_by_id({iid})")
xtk = aci.get_xtk_options_by_id(iid)
if isinstance(xtk, dict):
    print(f"  Keys: {list(xtk.keys())}")
    # Look for any db/host related fields
    for k, v in xtk.items():
        kl = k.lower()
        if any(word in kl for word in ["host","db","database","rds","endpoint","pg"]):
            print(f"  >>> RELEVANT: {k} = {v}")

# ── Step 6: Vault path discovery ─────────────────────────────────────────────
print("\n" + "─"*60)
print(f"6. Vault path discovery for '{INSTANCE}'")
tenant = INSTANCE.split("_")[0]
paths = [
    f"secret/campaign/techops-secrets/mdp/provisioning/tenant/{tenant}/{INSTANCE}",
    f"secret/campaign/techops-secrets/mdp/provisioning/tenant/{INSTANCE}/{INSTANCE}",
    f"secret/campaign/techops-secrets/tools/techops-tools/db/{INSTANCE}",
    f"secret/campaign/techops-secrets/mdp/provisioning/{INSTANCE}",
    f"secret/campaign/techops-secrets/mdp/provisioning/tenant/{tenant}",
]
for path in paths:
    r = vlib.read_vault_creds(token, path)
    if r.status_code == 200:
        data = r.json().get("data", {})
        print(f"  FOUND: {path}")
        print(f"  Keys: {list(data.keys())}")
        print(json.dumps(data, indent=4, default=str))
        break
    elif r.status_code == 403:
        print(f"  403 (no access): {path}")
    elif r.status_code == 404:
        print(f"  404 (not found): {path}")
    else:
        print(f"  HTTP {r.status_code}: {path}")

# ── Step 7: List vault path ───────────────────────────────────────────────────
print("\n" + "─"*60)
print(f"7. Vault LIST for tenant '{tenant}'")
list_paths = [
    f"secret/campaign/techops-secrets/mdp/provisioning/tenant/{tenant}",
    f"secret/campaign/techops-secrets/mdp/provisioning/tenant",
]
for path in list_paths:
    r = vlib.list_vault_creds(token, path)
    if r.status_code == 200:
        keys = r.json().get("data", {}).get("keys", [])
        print(f"  LIST {path}")
        print(f"  Keys: {keys}")
        # Look for this instance
        matches = [k for k in keys if INSTANCE in k or tenant in k]
        if matches:
            print(f"  MATCHES for '{INSTANCE}': {matches}")
        break
    else:
        print(f"  HTTP {r.status_code}: {path}")

print(f"\n{'='*60}\nDone. Share the output above to identify the correct fields.\n")
