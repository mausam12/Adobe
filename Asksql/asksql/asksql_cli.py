"""
Cerebro / Jarvis Project
File: asksql_cli.py
Description: Interactive CLI for AskSQL — select connection method, pick tenant,
             ask questions in plain English.

Usage:
  python3 asksql_cli.py                         # auto-detect (local if on app server)
  python3 asksql_cli.py --method local           # local camp-db-params
  python3 asksql_cli.py --method ssh --host client-mkt-prod1-1.campaign.adobe.com
  python3 asksql_cli.py --method aci --instance client-mkt-prod --env prod
  python3 asksql_cli.py --mock                   # no DB needed (testing)
"""
import sys, os, argparse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from asksql import ask, classify_intent
from asksql_connection import ConnectionRouter
from asksql_ollama import check_ollama_health
from asksql_templates import QUERY_TEMPLATES

BOLD="\033[1m"; GREEN="\033[92m"; CYAN="\033[96m"
YELLOW="\033[93m"; DIM="\033[2m"; RESET="\033[0m"

def print_banner(proxy, models, method):
    print(f"\n{BOLD}{CYAN}{'═'*62}")
    print(f"  J.A.R.V.I.S  —  AskSQL Campaign DB Agent")
    print(f"{'═'*62}{RESET}")
    print(f"  {DIM}Method  :{RESET} {method}")
    print(f"  {DIM}Host    :{RESET} {proxy.host}")
    print(f"  {DIM}Database:{RESET} {proxy.database}")
    print(f"  {DIM}Ollama  :{RESET} {'✓ ' + ', '.join(models[:2]) if models else '✗ (templates only)'}")
    print(f"\n  {DIM}Built-in intents ({len(QUERY_TEMPLATES)}):{RESET}")
    for k in list(QUERY_TEMPLATES.keys())[:8]:
        print(f"    {GREEN}·{RESET} {k.replace('_',' ')}")
    print(f"    {DIM}... and {len(QUERY_TEMPLATES)-8} more{RESET}")
    print(f"\n  {DIM}Type 'list' to see all intents, 'help' for examples, 'exit' to quit{RESET}")
    print(f"{CYAN}{'─'*62}{RESET}\n")

def print_result(out):
    if out.get("error"):
        print(f"\n  \033[91m✗ {out['error']}\033[0m\n"); return
    print(f"\n  {DIM}Intent  :{RESET} {out['intent']}")
    print(f"  {DIM}Rows    :{RESET} {out['row_count']}")
    print(f"  {DIM}Time    :{RESET} {out['timing'].get('total_secs','?')}s")
    if out["rows"]:
        print(f"\n  {BOLD}First row:{RESET}")
        print(f"  {DIM}{out['rows'][0]}{RESET}")
    if out.get("summary"):
        print(f"\n  {BOLD}{CYAN}Summary:{RESET}\n  {out['summary']}")
    print(f"\n{CYAN}{'─'*62}{RESET}")

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--method", choices=["auto","local","ssh","aci"], default="auto")
    parser.add_argument("--host",     help="App server hostname (for --method ssh)")
    parser.add_argument("--instance", help="Campaign instance name (for --method aci)")
    parser.add_argument("--env",      default="prod", help="ACI environment (default: prod)")
    parser.add_argument("--ssh-user", default="neolane")
    parser.add_argument("--ssh-key",  default=None)
    parser.add_argument("--mock",     action="store_true")
    args = parser.parse_args()

    health = check_ollama_health()
    models = health["models"] if health["running"] else []
    router = ConnectionRouter(env=args.env, mock=args.mock)

    # Build proxy based on chosen method
    if args.mock:
        proxy = router.get_local()   # mock overrides everything
        method = "mock (no real DB)"
    elif args.method == "ssh" or args.host:
        if not args.host:
            print("--host required for --method ssh"); sys.exit(1)
        proxy = router.get_for_host(args.host, args.ssh_user, args.ssh_key)
        method = f"SSH → camp-db-params ({args.host})"
    elif args.method == "aci" or args.instance:
        if not args.instance:
            print("--instance required for --method aci"); sys.exit(1)
        proxy = router.get_for_instance(args.instance)
        method = f"ACI + Vault ({args.instance})"
    elif args.method == "local":
        proxy = router.get_local()
        method = "local camp-db-params"
    else:
        # Auto: prefer local if camp-db-params exists, else mock
        try:
            proxy = router.get_local()
            method = "local camp-db-params (auto-detected)"
        except Exception:
            proxy = ConnectionRouter(mock=True).get_local()
            method = "mock (camp-db-params not found — use --method ssh or --method aci)"

    print_banner(proxy, models, method)

    while True:
        try:
            query = input(f"{GREEN}Ask>{RESET} ").strip()
        except (KeyboardInterrupt, EOFError):
            print("\nBye.\n"); break
        if not query or query.lower() in ("exit","quit","q"):
            print("\nBye.\n"); break
        if query.lower() == "list":
            print(f"\n  All {len(QUERY_TEMPLATES)} built-in intents:")
            for k in QUERY_TEMPLATES: print(f"    · {k.replace('_',' ')}")
            print(); continue
        if query.lower() == "help":
            examples = ["show long running queries","find idle transactions",
                        "any blocking queries","what is the database size",
                        "show data retention settings","paused workflows",
                        "keep results flags","delivery list last 3 days",
                        "sms processing time","vacuum progress"]
            print(f"\n  Example questions:")
            for e in examples: print(f"    · {e}")
            print(); continue

        # Run the full pipeline — pass the connection proxy
        out = ask(query, connection_proxy=proxy, ollama_models=models)
        print_result(out)

if __name__ == "__main__":
    main()
