import boto3
import time
from datetime import datetime

# AWS Region
REGION = "us-west-2"

# Production instances
INSTANCES = {
    "pandoramedia-mkt-prod1-2": "i-0b5e37c8df1b05bb8",
    "pandoramedia-mkt-prod1-4": "i-013d8190a372a4f5c",
    "pandoramedia-shard-prod1-4": "i-060db2f3d36f91f13",
    "pandoramedia-shard-prod1-2": "i-0f3a54e41ab0bf131",
    "pandoramedia-mkt-prod1-3": "i-0164fcfac10d74acc",
    "pandoramedia-shard-prod1-3": "i-0f99d87cd08a844fe",
    "pandoramedia-shard-prod1-1": "i-063f65a4bc85d848c",
    "pandoramedia-mkt-prod1-5": "i-047ab9f19ae68329c",
    "pandoramedia-mkt-prod1-1": "i-0ec7185ba169314c0"
}

ec2 = boto3.client("ec2", region_name=REGION)


# Generate AMI name: pandoramedia-mkt-prod1-1-prod-20260428-1430
def generate_ami_name(base_name):
    now = datetime.utcnow()
    return f"{base_name}-prod-{now.strftime('%Y%m%d-%H%M')}"


def create_ami(name, instance_id):
    ami_name = generate_ami_name(name)

    print(f"\n[INFO] Creating AMI for {name}")
    print(f"[INFO] AMI Name: {ami_name}")

    try:
        response = ec2.create_image(
            InstanceId=instance_id,
            Name=ami_name,
            Description=f"Automated backup for {name}",
            NoReboot=False  # ✅ safer for production
        )

        ami_id = response["ImageId"]

        # Tag AMI
        ec2.create_tags(
            Resources=[ami_id],
            Tags=[
                {"Key": "Name", "Value": ami_name},
                {"Key": "Project", "Value": "asksql"},
                {"Key": "Env", "Value": "prod"},
                {"Key": "CreatedBy", "Value": "python-script"}
            ]
        )

        print(f"[SUCCESS] AMI started: {ami_id}")
        return ami_id

    except Exception as e:
        print(f"[ERROR] Failed for {name}: {e}")
        return None


def wait_for_ami(ami_id):
    print(f"[INFO] Waiting for AMI {ami_id} to be available...")

    while True:
        try:
            response = ec2.describe_images(ImageIds=[ami_id])
            state = response["Images"][0]["State"]

            print(f"[STATUS] {ami_id}: {state}")

            if state == "available":
                print(f"[DONE] AMI ready: {ami_id}")
                break
            elif state == "failed":
                print(f"[ERROR] AMI failed: {ami_id}")
                break

            time.sleep(20)

        except Exception as e:
            print(f"[ERROR] Checking AMI failed: {e}")
            break


def main():
    ami_ids = []

    # Step 1: Create AMIs
    for name, instance_id in INSTANCES.items():
        ami_id = create_ami(name, instance_id)
        if ami_id:
            ami_ids.append(ami_id)

    # Step 2: Wait for completion
    for ami_id in ami_ids:
        wait_for_ami(ami_id)


if __name__ == "__main__":
    main()
