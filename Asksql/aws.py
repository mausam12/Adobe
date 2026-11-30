#!/usr/bin/python3

#
# created by: Craig Bell
# create date: 01/16/2017
# description: Script changes an RDS instance to a different instance size
# JIRA Tools ticket: https://jira.corp.adobe.com/browse/CPGNTOOLS-40271
#
# Boto3 Methods used: client.modify_db_instance client.describe_db_instance
# Boto3 Documentation URL: http://boto3.readthedocs.io/en/latest/reference/services/rds.html
#

import json
import os
import sys
import boto3
from botocore.exceptions import ClientError
from botocore.config import Config
from vault import Vault
import datetime

AWS_CONFIG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'aws_accounts_config.json')


def _load_aws_accounts_config(config_path=AWS_CONFIG_FILE):
    if not os.path.isfile(config_path):
        print(f"Config file not found: {config_path}")
        sys.exit(1)

    with open(config_path) as f:
        data = json.load(f)

    if not isinstance(data, list) or len(data) == 0:
        print('Invalid config: expected a non-empty JSON list')
        sys.exit(1)

    required = ('account_id', 'profile', 'vault_path')
    for item in data:
        if not all(item.get(k) for k in required):
            print(f"Invalid config entry (required keys: {required}): {item}")
            sys.exit(1)

    return data


class Profile:
    def __init__(self, config_path=AWS_CONFIG_FILE):
        self.config_path = config_path

    def get_profile_dict(self):
        entries = _load_aws_accounts_config(self.config_path)
        self.profile_dict = {item['account_id']: item['profile'] for item in entries}
        return self.profile_dict

    def get_profile_list(self):
        profiles = self.get_profile_dict()
        self.profile_list = list(dict.fromkeys(profiles.values()))
        return self.profile_list


class Session:
    def __init__(self, profile_name, config_path=AWS_CONFIG_FILE):
        self.profile_name = profile_name

        entries = _load_aws_accounts_config(config_path)
        entry = next((item for item in entries if item['profile'] == profile_name), None)
        if not entry:
            print(f"Invalid profile name: {profile_name}")
            sys.exit(1)

        self.path = entry['vault_path']

        vlib2 = Vault()
        vault_token = vlib2.validate_vault_token()
        vault_creds = vlib2.read_vault_creds(vault_token, self.path)

        if vault_creds.status_code != 200:
            print(f"Unable to read Vault credentials for profile '{profile_name}' from '{self.path}'. status={vault_creds.status_code}")
            sys.exit(1)

        data = vault_creds.json().get('data', {})
        self.aws_access_key_id = data.get('aws_access_key_id')
        self.aws_secret_access_key = data.get('aws_secret_access_key')

        if not self.aws_access_key_id or not self.aws_secret_access_key:
            print(f"Vault response missing keys for profile '{profile_name}' at '{self.path}'")
            sys.exit(1)

    def get_session(self):
        self.session = boto3.Session(
            aws_access_key_id=self.aws_access_key_id,
            aws_secret_access_key=self.aws_secret_access_key,
        )
        return self.session


class Region:
    def __init__(self, session):
        self.session = session
        self.config = Config(retries=dict(max_attempts=15))

    def get_client(self):
        try:
            self.reg_client = self.session.client('ec2', config=self.config, region_name='us-west-2')
        except ClientError:
            sys.exit()

        return self.reg_client

    def get_regions(self):
        regions = [region['RegionName'] for region in self.reg_client.describe_regions()['Regions']]
        return regions


class STS:
    def __init__(self, session):
        self.session = session
        self.config = Config(retries=dict(max_attempts=15))

    def get_client(self):
        try:
            self.sts_client = self.session.client('sts', config=self.config)
        except ClientError:
            sys.exit()

        return self.sts_client

    def get_account(self):
        return self.sts_client.get_caller_identity()['Account']
