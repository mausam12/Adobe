"""
Cerebro / Jarvis Project
File: asksql_local_test.py
Description: Local test runner using ACI + Vault to connect to all Campaign DBs.
             No camp-db-params, no SSH tunnel needed — uses your existing
             vault.py and aci.py exactly as aws.py Session does.

Prerequisites:
  export VAULT_ADDR=https://your-vault.example.com
  export VAULT_TOKEN=your_token          (or VAULT_APP_ROLE_ID + VAULT_APP_ROLE_SECRET_ID)
  pip install psycopg2-binary --break-system-packages

Usage:
  # Ping one instance
  python3 asksql_local_test.py --instance client-mkt-prod

  # Ping all instances
  python3 asksql_local_test.py --all

  # Ask a question against one instance
  python3 asksql_local_test.py --instance client-mkt-prod \\
      --query "show long running queries"

  # Ask a question against ALL instances
  python3 asksql_local_test.py --all --query "database size"

  # Interactive CLI against one instance
  python3 asksql_local_test.py --instance client-mkt-prod --interactive

  # List all instance names from ACI (no DB connection)
  python3 asksql_local_test.py --list-instances
"""

import os, sys, argparse, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from asksql_aci_vault import AskSQLAciVault, CampaignDBProxy
from asksql import ask, classify_intent
from asksql_templates import QUERY_TEMPLATES

BOLD="\033[1m"; GREEN="\033[92m"; RED="\033[91m"
CYAN="\033[96m"; DIM="\033[2m"; RESET="\033[0m"


def check_env():
    """Verify required env vars are set before doing anything."""
    missing = [v for v in ["VAULT_ADDR", "VAULT_TOKEN"] if not os.getenv(v)]
    # Also accept app role auth
    if "VAULT_TOKEN" in missing:
        if os.getenv("VAULT_APP_ROLE_ID") and os.getenv("VAULT_APP_ROLE_SECRET_ID"):
            missing.remove("VAULT_TOKEN")
    if missing:
        print(f"\n{RED}Missing environment variables: {missing}{RESET}")
        print(f"\nSet them before running:")
        print(f"  export VAULT_ADDR=https://your-vault.example.com")
        print(f"  export VAULT_TOKEN=your_token")
        print(f"  # OR use app role auth:")
        print(f"  export VAULT_APP_ROLE_ID=your_role_id")
        print(f"  export VAULT_APP_ROLE_SECRET_ID=your_secret_id")
        sys.exit(1)


def print_result(instance_name: str, out: dict):
    if out.get("error"):
        print(f"\n  {RED}✗ [{instance_name}] {out['error']}{RESET}")
        return
    print(f"\n  {BOLD}[{instance_name}]{RESET}")
    print(f"  {DIM}Intent :{RESET} {out['intent']}  "
          f"{DIM}Rows:{RESET} {out['row_count']}  "
          f"{DIM}Time:{RESET} {out['timing'].get('total_secs','?')}s")
    for row in out["rows"][:3]:
        print(f"  {DIM}{row}{RESET}")
    if out.get("summary"):
        print(f"  {BOLD}Summary:{RESET} {out['summary']}")


def interactive(conn: CampaignDBProxy, ollama_models: list):
    """Interactive question loop for a single instance."""
    print(f"\n{BOLD}{CYAN}{'═'*62}")
    print(f"  AskSQL — ACI+Vault — {conn.instance_name}")
    print(f"{'═'*62}{RESET}")
    print(f"  {DIM}Host    :{RESET} {conn.host}")
    print(f"  {DIM}Database:{RESET} {conn.database}")
    print(f"  {DIM}Ollama  :{RESET} {'✓ models available' if ollama_models else '✗ (templates only)'}")
    print(f"  {DIM}Type a question, 'list' for intents, 'exit' to quit{RESET}")
    print(f"{CYAN}{'─'*62}{RESET}\n")

    while True:
        try:
            q = input(f"{GREEN}Ask>{RESET} ").strip()
        except (KeyboardInterrupt, EOFError):
            print("\nBye."); break
        if not q or q.lower() in ("exit", "quit", "q"):
            print("Bye."); break
        if q.lower() == "list":
            for k in QUERY_TEMPLATES:
                print(f"  · {k.replace('_', ' ')}")
            print()
            continue

        out = ask(q, connection_proxy=conn, ollama_models=ollama_models)
        print_result(conn.instance_name, out)
        print()


def main():
    parser = argparse.ArgumentParser(
        description="AskSQL local test via ACI + Vault"
    )
    parser.add_argument("--instance",    "-i", help="Single Campaign instance name")
    parser.add_argument("--all",         "-a", action="store_true",
                        help="Connect to all instances from ACI")
    parser.add_argument("--instances",   help="Comma-separated list of instance names")
    parser.add_argument("--query",       "-q", help="NL query to run")
    parser.add_argument("--interactive", action="store_true",
                        help="Interactive CLI (requires --instance)")
    parser.add_argument("--list-instances", action="store_true",
                        help="List all ACI instance names (no DB connection)")
    parser.add_argument("--env",         default="prod",
                        help="ACI environment (default: prod)")
    parser.add_argument("--vault-path",  help="Override Vault path template "
                        "(default: secret/campaign/techops-secrets/tools/techops-tools/db/{instance_name})")
    parser.add_argument("--ping-only",   action="store_true",
                        help="Only test connectivity, no query")
    args = parser.parse_args()

    check_env()

    # Ollama (optional — for NL summarization)
    try:
        from asksql_ollama import check_ollama_health
        h = check_ollama_health()
        ollama_models = h["models"] if h["running"] else []
    except Exception:
        ollama_models = []

    # Init ACI + Vault agent
    agent = AskSQLAciVault(env=args.env)

    # Override vault path if provided
    if args.vault_path:
        agent.VAULT_PATH_TEMPLATE = args.vault_path
        print(f"[INFO] Using custom Vault path: {args.vault_path}")

    # ── List instances only ────────────────────────────────────────────────────
    if args.list_instances:
        names = agent.list_all_instances()
        print(f"\nAll Campaign instances in ACI (env={args.env}):\n")
        for n in names:
            print(f"  {n}")
        print(f"\nTotal: {len(names)}")
        return

    # ── Determine which instances to test ─────────────────────────────────────
    if args.all:
        instance_names = agent.list_all_instances(env_filter=args.env)
        if not instance_names:
            print(f"{RED}No instances found in ACI for env={args.env}{RESET}")
            sys.exit(1)
    elif args.instances:
        instance_names = [i.strip() for i in args.instances.split(",") if i.strip()]
    elif args.instance:
        instance_names = [args.instance]
    else:
        parser.print_help()
        print(f"\n{YELLOW}Examples:{RESET}")
        print(f"  python3 asksql_local_test.py --list-instances")
        print(f"  python3 asksql_local_test.py --instance client-mkt-prod --ping-only")
        print(f"  python3 asksql_local_test.py --instance client-mkt-prod --query 'show long running queries'")
        print(f"  python3 asksql_local_test.py --instance client-mkt-prod --interactive")
        print(f"  python3 asksql_local_test.py --all --query 'database size'")
        sys.exit(0)

    # ── Ping only ──────────────────────────────────────────────────────────────
    if args.ping_only or (not args.query and not args.interactive):
        agent.ping_all(instance_names)
        return

    # ── Single instance interactive ────────────────────────────────────────────
    if args.interactive:
        if len(instance_names) != 1:
            print(f"{RED}--interactive requires exactly one --instance{RESET}")
            sys.exit(1)
        conn = agent.get_connection(instance_names[0])
        result = conn.ping()
        if not result["ok"]:
            print(f"{RED}Cannot connect: {result.get('error')}{RESET}")
            sys.exit(1)
        print(f"{GREEN}✓ Connected ({result['pg_version']}, {result['db_size']}){RESET}")
        interactive(conn, ollama_models)
        return

    # ── Run query against one or all instances ─────────────────────────────────
    if args.query:
        intent = classify_intent(args.query)
        print(f"\n{BOLD}Query:{RESET} \"{args.query}\"  →  intent: {intent}")
        print(f"Instances: {len(instance_names)}\n")

        for name in instance_names:
            try:
                conn = agent.get_connection(name)
                out  = ask(args.query, connection_proxy=conn,
                           ollama_models=ollama_models)
                print_result(name, out)
            except Exception as e:
                print(f"\n  {RED}✗ [{name}] {e}{RESET}")

        print()
        return

    # Default: ping
    agent.ping_all(instance_names)


if __name__ == "__main__":
    main()
