# This code was originaly written by Marko Pellika. Did some modification
# to use our libraries
# updated by: Ankit Agnihotri
# created on: 04/06/2023
# updated on: 12/26/2023
# update by: Sanjeev Kumar
# updated on: 06/20/2025
# description: Get Campaign Customer info using ACI APIs

import json
import requests
from ims import IMS


class Aci():
    """Class for ACI operations
    """

    def __init__(self, env):
        self.instance = {}

        self.databaseconfig = {}
        self.instace_data_collection = {}

        # Access token for ACI API
        self.ims = IMS(env)
        self.client_id = self.ims.get_client_id()
        self.access_token = self.ims.get_access_token()
        self.config_values = self.ims.get_config_values(env)

    def describe_appservers(self):
        if len(self.appservers) == 0:
            return

        # Find key length
        max_length = 8
        for k in self.appservers[0].keys():
            if len(k) > max_length:
                max_length = len(k)
        self.instace_data_collection['app_servers'] = {}
        for index, appserver in enumerate(self.appservers):
            self.instace_data_collection['app_servers'][index] = appserver

    def describe_databaseconfig(self):
        if len(self.databaseconfig) == 0:
            self.instace_data_collection['database_config'] = {}
            return
        self.instace_data_collection['database_config'] = self.databaseconfig

    def describe_instance(self):
        if len(self.instance) == 0:
            return

        # Find key length
        max_length = 8
        for k in self.instance.keys():
            if len(k) > max_length:
                max_length = len(k)

        self.instace_data_collection['instances'] = {}
        for k in sorted(list(self.instance.keys())):
            self.instace_data_collection['instances'][k] = self.instance[k]

    def get_appservers_by_id(self, iid):
        self.appservers = []
        headers = {
            "accept": "application/json",
            "content-accept": "application/json",
            "Authorization": "Bearer " + self.access_token,
            "x-api-key": self.client_id
        }

        params = {
            "limit": 20
        }

        res = requests.get(self.config_values['aci'] + '/campaign/instances/' + iid + "/appservers",
                           params=params, headers=headers)

        data = json.loads(res.content)

        for appserver in data['results']:
            self.appservers.append(appserver)

        return self.appservers

    def get_xtk_options_by_id(self, iid):

        headers = {
            "accept": "application/json",
            "content-accept": "application/json",
            "Authorization": "Bearer " + self.access_token,
            "x-api-key": self.client_id
        }

        res = requests.get(self.config_values['aci'] + '/campaign/instances/' + iid + "/databaseconfig",
                           params={}, headers=headers)

        self.databaseconfig = json.loads(res.content)

        return self.databaseconfig

    def get_instance(self, keyword):

        headers = {
            "accept": "application/json",
            "content-accept": "application/json",
            "Authorization": "Bearer " + self.access_token,
            "x-api-key": self.client_id
        }

        params = {
            "limit": 10,
            "property": ["instance_url~" + keyword]
        }

        res = requests.get(self.config_values['aci'] + '/campaign/instances',
                           params=params, headers=headers)

        data = json.loads(res.content)

        if len(data['results']) == 0:
            print("[LOG] No results found, try with another keyword")
            return None

        if len(data['results']) > 1:
            print(f"[LOG] Found following instances:")
            for i in data['results']:
                print(i['instance_url'])
            if 'next' in data['_page']:
                print("... <and more>")
            print(
                f"\n[LOG] Found too many matching instances, please refine your search")

            return None

        self.instance = data['results'][0]

        return self.instance

    def get_instance_version(self, keyword):

        headers = {
            "accept": "application/json",
            "content-accept": "application/json",
            "Authorization": "Bearer " + self.access_token,
            "x-api-key": self.client_id
        }

        params = {
            "limit": 10,
            "property": ["instance_url~" + keyword]
        }

        res = requests.get(self.config_values['aci'] + '/campaign/instances',
                           params=params, headers=headers)

        data = json.loads(res.content)

        if len(data['results']) == 0:
            print("[LOG] No results found, try with another keyword")
            return None

        self.instance = data['results'][0]

        return data['results'][0]['version']

    def get_details_by_instance_name(self, keyword):
        headers = {
            "accept": "application/json",
            "content-accept": "application/json",
            "Authorization": "Bearer " + self.access_token,
            "x-api-key": self.client_id
        }

        params = {
            "limit": 10,
            "property": ["instance_name~" + keyword]
        }

        res = requests.get(
            self.config_values['aci'] + '/campaign/instances', params=params, headers=headers)
        data = json.loads(res.content)

        if not data.get('results'):
            print(f"[LOG] No results found for instance: {keyword}")
            return None

        for result in data['results']:
            if result['instance_name'] == keyword:
                print(f"[LOG] Found the instance name: {keyword}")
                self.instance = result
                return self.instance

        found_instances = [r['instance_name'] for r in data['results']]
        print(
            f"[LOG] No instance name '{keyword}'. Found: {', '.join(found_instances)}")
        return None

    def get_cloud_account_details(self, account_id):
        """Fetch cloud account metadata (ID, name, version) using instance_id."""
        headers = {
            "accept": "application/json",
            "content-accept": "application/json",
            "Authorization": "Bearer " + self.access_token,
            "x-api-key": self.client_id
        }

        params = {
            "limit": 1,
            "property": [f"account_id=={account_id}"]
        }

        try:
            res = requests.get(
                self.config_values['aci'] + '/accounts', params=params, headers=headers)
            res.raise_for_status()
            data = res.json()
            results = data.get("results", [])
            if not results:
                return None
            return results[0]
        except Exception:
            return None

    def get_raw_db_configs(self, instance_id) -> dict:
        headers = {
            "accept": "application/json",
            "content-accept": "application/json",
            "Authorization": "Bearer " + self.access_token,
            "x-api-key": self.client_id
        }

        url = f"{self.config_values['aci']}/campaign/instances/{instance_id}/databaseconfigs"
        params = {"limit": 1}

        try:
            res = requests.get(url, headers=headers, params=params)
            res.raise_for_status()
            data = res.json().get("results", [])
            return data[0] if data else {}
        except Exception as e:
            print(
                f"[WARN] Failed to fetch DB config for instance_id '{instance_id}': {e}")
            return {}

    def get_raw_db_engines(self, instance_id) -> dict:
        headers = {
            "accept": "application/json",
            "content-accept": "application/json",
            "Authorization": "Bearer " + self.access_token,
            "x-api-key": self.client_id
        }

        url = f"{self.config_values['aci']}/campaign/instances/{instance_id}/dbengines"
        params = {"limit": 1}

        try:
            res = requests.get(url, headers=headers, params=params)
            res.raise_for_status()
            data = res.json().get("results", [])
            return data[0] if data else {}
        except Exception as e:
            print(
                f"[WARN] Failed to fetch DB engine config for instance_id '{instance_id}': {e}")
            return {}

    def get_alb_details_by_instance_name(self, instance_id) -> dict:
        headers = {
            "accept": "application/json",
            "content-accept": "application/json",
            "Authorization": "Bearer " + self.access_token,
            "x-api-key": self.client_id
        }

        url = f"{self.config_values['aci']}/campaign/instances/{instance_id}/loadbalancers"
        params = {"limit": 1}

        try:
            res = requests.get(url, headers=headers)
            res.raise_for_status()
            data = res.json().get("results", [])
            return data[0] if data else {}
        except Exception as e:
            print(
                f"[WARN] Failed to fetch Load Balancer details for instance_id '{instance_id}': {e}")
            return {}

    ########################################################################################################
    def get_details_by_host_name(self, keyword):
        headers = {
            "accept": "application/json",
            "content-accept": "application/json",
            "Authorization": "Bearer " + self.access_token,
            "x-api-key": self.client_id
        }

        params = {
            "limit": 10,
            "property": ["hostname~" + keyword]
        }

        res = requests.get(
            self.config_values['aci'] + '/campaign/appservers', params=params, headers=headers)
        data = json.loads(res.content)
        if len(data['results']) == 0:
            print("[LOG] No results found, try with another keyword")
            return None

        if len(data['results']) > 1:
            print("[LOG] Found following hostname:")
            for i in data['results']:
                print(i['hostname'])
            if 'next' in data['_page']:
                print("... <and more>")
            print(
                "\n[LOG] Found too many matching hostname, please refine your search")

            return None
        self.hostname = data['results'][0]
        return self.hostname

    def get_appserver_details_by_hostname(self, app_server_id) -> dict:
        headers = {
            "accept": "application/json",
            "content-accept": "application/json",
            "Authorization": "Bearer " + self.access_token,
            "x-api-key": self.client_id
        }

        url = f"{self.config_values['aci']}/campaign/appservers/{app_server_id}"
        params = {"limit": 1}

        try:
            res = requests.get(url, headers=headers, params=params)
            res.raise_for_status()
            data = res.json().get("results", [])
            print(data)
            return data[0] if data else {}
        except Exception as e:
            print(
                f"[WARN] Failed to fetch appserver details for App Server '{app_server_id}': {e}")
            return {}

    def get_osinfo_by_hostname(self, app_server_id):
        headers = {
            "accept": "application/json",
            "content-accept": "application/json",
            "Authorization": "Bearer " + self.access_token,
            "x-api-key": self.client_id
        }

        url = f"{self.config_values['aci']}/campaign/appservers/{app_server_id}/osinfo"

        try:
            res = requests.get(url, headers=headers)
            res.raise_for_status()
            return res.json()
        except Exception as e:
            print(
                f"[WARN] Failed to fetch os info for App Server '{app_server_id}': {e}")
            return {}

    ########################################################################################################
    def get_alb_id(self) -> dict:
        headers = {
            "accept": "application/json",
            "content-accept": "application/json",
            "Authorization": "Bearer " + self.access_token,
            "x-api-key": self.client_id
        }

        url = f"{self.config_values['aci']}/campaign/loadbalancers"

        try:
            res = requests.get(url, headers=headers)
            res.raise_for_status()
            data = res.json().get("results", [])
            return data if data else {}
        except Exception as e:
            print(f"[WARN] Failed to fetch Load Balancer ID: {e}")
            return {}

    def get_alb_details(self, loadbalancer_id) -> dict:
        headers = {
            "accept": "application/json",
            "content-accept": "application/json",
            "Authorization": "Bearer " + self.access_token,
            "x-api-key": self.client_id
        }

        url = f"{self.config_values['aci']}/campaign/loadbalancers/{loadbalancer_id}"
        params = {"limit": 1}

        try:
            res = requests.get(url, headers=headers, params=params)
            res.raise_for_status()
            data = res.json().get("results", [])
            return data[0] if data else {}
        except Exception as e:
            print(f"[WARN] Failed to fetch Load Balancer details: {e}")
            return {}

    ########################################################################################################
    def get_cdn_id(self) -> dict:
        headers = {
            "accept": "application/json",
            "content-accept": "application/json",
            "Authorization": "Bearer " + self.access_token,
            "x-api-key": self.client_id
        }

        url = f"{self.config_values['aci']}/campaign/cachingservers"
        params = {"limit": 10000}

        try:
            res = requests.get(url, headers=headers, params=params)
            res.raise_for_status()
            data = res.json().get("results", [])
            return data if data else {}
        except Exception as e:
            print(f"[WARN] Failed to fetch Caching Server ID: {e}")
            return {}

    def get_cdn_details(self, cachingServerId) -> dict:
        headers = {
            "accept": "application/json",
            "content-accept": "application/json",
            "Authorization": "Bearer " + self.access_token,
            "x-api-key": self.client_id
        }

        url = f"{self.config_values['aci']}/campaign/cachingservers/{cachingServerId}"

        try:
            res = requests.get(url, headers=headers)
            res.raise_for_status()
            data = res.json().get("results", [])
            return data if data else {}
        except Exception as e:
            print(f"[WARN] Failed to fetch Caching Server details: {e}")
            return {}

    ########################################################################################################
    def get_zone_id(self) -> dict:
        headers = {
            "accept": "application/json",
            "content-accept": "application/json",
            "Authorization": "Bearer " + self.access_token,
            "x-api-key": self.client_id
        }

        url = f"{self.config_values['aci']}/campaign/zones"

        try:
            res = requests.get(url, headers=headers)
            res.raise_for_status()
            data = res.json().get("results", [])
            return data if data else {}
        except Exception as e:
            print(f"[WARN] Failed to fetch zone id: {e}")
            return {}

    def get_zone_details(self, zone_id) -> dict:
        headers = {
            "accept": "application/json",
            "content-accept": "application/json",
            "Authorization": "Bearer " + self.access_token,
            "x-api-key": self.client_id
        }

        url = f"{self.config_values['aci']}/campaign/zones/{zone_id}"

        try:
            res = requests.get(url, headers=headers)
            res.raise_for_status()
            data = res.json().get("results", [])
            return data if data else {}
        except Exception as e:
            print(
                f"[WARN] Failed to fetch zone details details for '{zone_id}' : {e}")
            return {}

    def get_zone_record_details(self, zone_id) -> dict:
        headers = {
            "accept": "application/json",
            "content-accept": "application/json",
            "Authorization": "Bearer " + self.access_token,
            "x-api-key": self.client_id
        }

        url = f"{self.config_values['aci']}/campaign/zones/{zone_id}/records"

        try:
            res = requests.get(url, headers=headers)
            res.raise_for_status()
            data = res.json().get("results", [])
            return data if data else {}
        except Exception as e:
            print(
                f"[WARN] Failed to fetch record details details for '{zone_id}' : {e}")
            return {}

    ########################################################################################################
    def get_record_id(self) -> dict:
        headers = {
            "accept": "application/json",
            "content-accept": "application/json",
            "Authorization": "Bearer " + self.access_token,
            "x-api-key": self.client_id
        }

        url = f"{self.config_values['aci']}/campaign/records"

        try:
            res = requests.get(url, headers=headers)
            res.raise_for_status()
            data = res.json().get("results", [])
            return data if data else {}
        except Exception as e:
            print(f"[WARN] Failed to fetch record name: {e}")
            return {}

    def get_domain_id(self) -> dict:
        headers = {
            "accept": "application/json",
            "content-accept": "application/json",
            "Authorization": "Bearer " + self.access_token,
            "x-api-key": self.client_id
        }

        url = f"{self.config_values['aci']}/campaign/domains"

        try:
            res = requests.get(url, headers=headers)
            res.raise_for_status()
            data = res.json().get("results", [])
            return data if data else {}
        except Exception as e:
            print(f"[WARN] Failed to fetch domain name: {e}")
            return {}

    def get_os_info(self) -> dict:
        headers = {
            "accept": "application/json",
            "content-accept": "application/json",
            "Authorization": "Bearer " + self.access_token,
            "x-api-key": self.client_id
        }

        url = f"{self.config_values['aci']}/campaign/osinfo"

        try:
            res = requests.get(url, headers=headers)
            res.raise_for_status()
            data = res.json().get("results", [])
            return data if data else {}
        except Exception as e:
            print(f"[WARN] Failed to OS info: {e}")
            return {}

    def get_vpn(self) -> dict:
        headers = {
            "accept": "application/json",
            "content-accept": "application/json",
            "Authorization": "Bearer " + self.access_token,
            "x-api-key": self.client_id
        }

        url = f"{self.config_values['aci']}/campaign/vpns"

        try:
            res = requests.get(url, headers=headers)
            res.raise_for_status()
            data = res.json().get("results", [])
            return data if data else {}
        except Exception as e:
            print(f"[WARN] Failed to VPN details: {e}")
            return {}

    def get_customer_name(self, ims_org_id) -> dict:
        headers = {
            "accept": "application/json",
            "content-accept": "application/json",
            "Authorization": "Bearer " + self.access_token,
            "x-api-key": self.client_id
        }

        url = f"{self.config_values['aci']}/campaign/customers"
        params = {"limit": 1, "property": [f"ims_org_id=={ims_org_id}"]}
        try:
            res = requests.get(url, headers=headers, params=params)
            res.raise_for_status()
            data = res.json().get("results", [])
            return data if data else {}
        except Exception as e:
            print(f"[WARN] Failed to fetch customer name: {e}")
            return {}

    def get_customer_instances_by_ims_org_id(self, ims_org_id) -> dict:
        headers = {
            "accept": "application/json",
            "content-accept": "application/json",
            "Authorization": "Bearer " + self.access_token,
            "x-api-key": self.client_id
        }
        url = f"{self.config_values['aci']}/campaign/instances"
        params = {"property": [f"ims_org_id=={ims_org_id}"]}
        try:
            res = requests.get(url, headers=headers, params=params)
            res.raise_for_status()
            data = res.json().get("results", [])
            return data if data else {}
        except Exception as e:
            print(f"[WARN] Failed to fetch customer instances: {e}")
            return {}
    #######################################################################################################
