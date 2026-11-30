import requests
import os

class Vault:
    """ Class to inherit modules regarding Vault"""


    def get_vault_token(self):
        """Method to create new Vault token"""

        app_role_id = os.environ['VAULT_APP_ROLE_ID']
        app_role_secret_id = os.environ['VAULT_APP_ROLE_SECRET_ID']
        vault_addr = os.environ['VAULT_ADDR']
        url = vault_addr + '/v1/auth/approle/login'
        data = {
            "role_id":app_role_id,
            "secret_id":app_role_secret_id
        }
        response = requests.request("POST", url, data=data)
        return response

    def read_vault_creds(self,vault_token,path):
        """Method to read Vault credentials"""

        vault_addr = os.environ['VAULT_ADDR']
        url = vault_addr + '/v1/' + path
        headers = {
            'X-Vault-Token': vault_token,
            }
        response = requests.request("GET", url, headers=headers)
        return response

    def list_vault_creds(self,vault_token,path):
        """Method to list Vault credentials"""

        vault_addr = os.environ['VAULT_ADDR']
        url = vault_addr + '/v1/' + path
        headers = {
            'X-Vault-Token': vault_token,
            }
        response = requests.request("LIST", url, headers=headers)
        return response

    def write_vault_creds(self,vault_token,path,data):
        """Method to write Vault credentials (Under construction)"""

        vault_addr = os.environ['VAULT_ADDR']
        url = vault_addr + '/v1/' + path
        headers = {
            'X-Vault-Token': vault_token,
            'Content-Type': 'application/json'
            }
        response = requests.request("POST", url, headers=headers, data=data)
        return response

    def tokenttl_vault_creds(self,vault_token):
        """Method to get Vault token ttl"""

        vault_addr = os.environ['VAULT_ADDR']
        url = vault_addr + '/v1/auth/token/lookup-self'
        headers = {
            'X-Vault-Token': vault_token,
            }
        response = requests.request("GET", url, headers=headers)
        return response

    def validate_vault_token(self):
        """Method to validate current Vault token from environment variable and create an new one
        if current expired. Finally, returning a valid token"""

        current_token = os.environ['VAULT_TOKEN']
        ttl = self.tokenttl_vault_creds(current_token)
        if ttl.status_code != 200:
            current_token = self.get_vault_token().json()['auth']['client_token']
            os.environ['VAULT_TOKEN'] = current_token
        else:
            current_token = current_token
        return current_token
