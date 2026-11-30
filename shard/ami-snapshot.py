import boto3
import time
from datetime import datetime

# AWS Region
REGION = "us-west-2"

# Your instances
INSTANCES = {
    "pandoramedia-mkt-stage2-1": "i-04094baf0d530c09d",
    "pandoramedia-mkt-stage2-2": "i-04343972184be24ab",
    "pandoramedia-mkt-stage2-3": "i-05d94378a4405b32a",
    "pandoramedia-mkt-stage2-4": "i-0265396e17b53aa66",
    "pandoramedia-shard-stage1-2": "i-0b8d927b4917b4bd7",
    "pandoramedia-shard-stage1-1": "i-03d91a706e56dcd6e"
}

ec2 = boto3.client("ec2", region_name=REGION)


# Generate AMI name: pandoramedia-mkt-stage2-1-mar20-1430
def generate_ami_name(base_name):
    now = datetime.utcnow()
    return f"{base_name}-{now.strftime('%b%d-%H%M').lower()}"


def create_ami(name, instance_id):
    ami_name = generate_ami_name(name)

    print(f"\n[INFO] Creating AMI for {name}")
    print(f"[INFO] AMI Name: {ami_name}")

    try:
        response = ec2.create_image(
            InstanceId=instance_id,
            Name=ami_name,
            Description=f"Automated backup for {name}",
            NoReboot=True  # Change to False for production consistency
        )

        ami_id = response["ImageId"]

        # Tag AMI
        ec2.create_tags(
            Resources=[ami_id],
            Tags=[
                {"Key": "Name", "Value": ami_name},
                {"Key": "Project", "Value": "asksql"},
                {"Key": "Env", "Value": "stage"},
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
