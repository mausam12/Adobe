import concurrent.futures
import re
import requests
import urllib3
import sys

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

MAX_ATTEMPTS = 20
STABLE_AFTER = 5
TIMEOUT = 5


def load_hosts(filepath):
    hosts = []
    with open(filepath) as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            host = re.sub(r'\(.*?\)', '', line).strip()
            if host:
                hosts.append(host)
    return hosts


def extract_localhost(text):
    match = re.search(r"localHost='([^']+)'", text)
    return match.group(1) if match else None


def probe_host(host):
    url = f"https://{host}/r/test"
    seen = set()
    stable_count = 0

    for _ in range(MAX_ATTEMPTS):
        try:
            resp = requests.get(url, timeout=TIMEOUT, verify=False, allow_redirects=True)
            local_host = extract_localhost(resp.text)
            if local_host:
                if local_host not in seen:
                    seen.add(local_host)
                    stable_count = 0
                else:
                    stable_count += 1
            else:
                stable_count += 1
        except Exception:
            stable_count += 1

        if stable_count >= STABLE_AFTER:
            break

    return sorted(seen)


def trim_to_base(local_host):
    """e.g. vetir-mkt-dev1-1 -> vetir-mkt-dev1"""
    return re.sub(r'-\d+$', '', local_host)


def main():
    if len(sys.argv) < 2:
        print("Usage: python probe_full.py <hosts_file> [output_file]")
        sys.exit(1)

    hosts_file = sys.argv[1]
    output_file = sys.argv[2] if len(sys.argv) > 2 else "output.txt"

    hosts = load_hosts(hosts_file)
    print(f"Loaded {len(hosts)} hosts from {hosts_file}")

    # Step 1: Probe neolane hosts
    print("\n[Step 1] Probing neolane hosts...")
    all_local_hosts = set()

    with concurrent.futures.ThreadPoolExecutor(max_workers=10) as executor:
        futures = {executor.submit(probe_host, host): host for host in hosts}
        for future in concurrent.futures.as_completed(futures):
            host = futures[future]
            backends = future.result()
            if backends:
                print(f"  {host:50s} -> {', '.join(backends)}")
                all_local_hosts.update(backends)
            else:
                print(f"  {host:50s} -> NO RESPONSE")

    # Step 2: Derive base names and generate campaign.adobe.com hosts 1-5
    base_names = sorted(set(trim_to_base(lh) for lh in all_local_hosts))
    campaign_hosts = [
        f"{base}-{i}.campaign.adobe.com"
        for base in base_names
        for i in range(1, 6)
    ]
    print(f"\n[Step 2] Probing {len(campaign_hosts)} campaign.adobe.com hosts (1-5 per base)...")

    with concurrent.futures.ThreadPoolExecutor(max_workers=20) as executor:
        futures = {executor.submit(probe_host, h): h for h in campaign_hosts}
        for future in concurrent.futures.as_completed(futures):
            h = futures[future]
            backends = future.result()
            if backends:
                print(f"  {h:60s} -> {', '.join(backends)}")
                all_local_hosts.update(backends)  # add newly discovered backends
            else:
                print(f"  {h:60s} -> NO RESPONSE")

    # Write final deduplicated sorted list
    with open(output_file, "w") as f:
        for lh in sorted(all_local_hosts):
            f.write(lh + "\n")

    print(f"\nTotal unique backends found: {len(all_local_hosts)}")
    print(f"Written to: {output_file}")


if __name__ == "__main__":
    main()
