from collections import defaultdict

# Input and output file names
input_file = "arn-list.txt"
output_file = "grouped_arns.txt"

# Dictionary to group ARNs by account ID (5th column in ARN)
groups = defaultdict(list)

# Read input file and group lines
with open(input_file, "r") as f:
    for line in f:
        line = line.strip()
        if line:
            parts = line.split(":")
            if len(parts) >= 5:
                account_id = parts[4]  # 5th column = AWS Account ID
                groups[account_id].append(line)

# Write grouped ARNs into one file
with open(output_file, "w") as f:
    for account_id, arns in groups.items():
        f.write(f"### Account ID: {account_id} ###\n")
        for arn in arns:
            f.write(arn + "\n")
        f.write("\n")

print(f"Grouped ARNs written to {output_file}")
