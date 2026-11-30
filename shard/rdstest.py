import boto3

region = 'us-west-2'
client = boto3.client('rds', region_name=region)

rds_list = [
    'pandoramedia-mkt-prod1',
    'pandoramedia-shard-prod1-1',
    'pandoramedia-shard-prod1-2',
    'pandoramedia-shard-prod1-3',
    'pandoramedia-shard-prod1-4',
]

name = "-apr29"

def rds_snapshot(rds_s):
    snapshot_name = rds_s + name
    print(f"Creating snapshot: {snapshot_name}")

    response = client.create_db_snapshot(
        DBInstanceIdentifier=rds_s,
        DBSnapshotIdentifier=snapshot_name
    )

    print(response)

for rds_s in rds_list:
    rds_snapshot(rds_s)
