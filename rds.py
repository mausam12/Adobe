import boto3



region = 'ap-southeast-1'
client = boto3.client('rds', region_name=region)

rds_list = ['acsqeprod-mkt-prod31','acsqeprod-shard-prod31-1','acsqeprod-shard-prod31-2']
name = "-mar27"

def rds_snapshot(rds_s):
    snapshot_name = rds_s + name
    print(snapshot_name)
    response = client.create_db_snapshot(
        DBInstanceIdentifier=rds_s,
        DBSnapshotIdentifier=snapshot_name,
        # Identifiers must begin with a letter; must contain only ASCII letters, digits, and hyphens;
    )
    print(response)
    


for rds_s in rds_list:
    rds_snapshot(rds_s)
