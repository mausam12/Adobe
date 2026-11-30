import requests
import os
import configparser

from vault import Vault


class IMS:
    def __init__(self, env):
        self.config = self.get_config_values(env)
        self.vlib = Vault()
        self.vault_token = self.vlib.validate_vault_token()
        self.ims_client = self.get_client_id_secret()
        self.token = self.create_access_token()

    """ Class to inherit modules regarding IMS"""

    # def validate_access_token(self,env,access_token):

    # def validate_refresh_token(self,env,refresh_token):

    def get_ims_client(self):
        return self.ims_client

    def get_token(self):
        return self.token

    def get_access_token(self):
        return self.token.json()['access_token']   # IMS Access token in str

    def get_client_id(self):
        return self.ims_client.json()['data']['client_id']

    def get_client_id_secret(self):
        """Method to get client_id, client_secret and auth_code from Vault"""
        path = self.config['path']
        client_id_secret = self.vlib.read_vault_creds(self.vault_token, path)
        return client_id_secret

    def create_access_token(self):
        ims_url = self.config['ims']
        client_id = self.ims_client.json()['data']['client_id']
        client_secret = self.ims_client.json()['data']['client_secret']
        grant_type = 'authorization_code'
        code = self.ims_client.json()['data']['auth_code']
        url = ims_url + '/ims/token/v1/'
        payload = {
            'client_id': client_id,
            'client_secret': client_secret,
            'grant_type': grant_type,
            'code': code
        }
        headers = {
            'Content-Type': 'application/x-www-form-urlencoded'
        }
        response = requests.post(url, data=payload, headers=headers)
        return response

    def get_config_values(self, env):
        """Module to read and return configuration parameters"""

        configDict = {}
        configParser = configparser.RawConfigParser()
        configFilePath = os.environ['CONF_PATH'] + '/' + 'campaign.conf'
        configParser.read(configFilePath)
        configDict['stage'] = {
            'ims': configParser.get('IMS_Urls', 'stage'),
            'ipaas': configParser.get('IPAAS_Urls', 'stage'),
            'path': configParser.get('VAULT_Path', 'stage_path'),
            'aci': configParser.get('ACI_Urls', 'stage'),
            'base_vault_path': configParser.get('VAULT_Path', 'base_path')
        }
        configDict['dev'] = {
            'cerebrourl': configParser.get('Cerebro_Urls', 'dev'),
            'ims': configParser.get('IMS_Urls', 'dev'),
            'ipaas': configParser.get('IPAAS_Urls', 'dev'),
            'path': configParser.get('VAULT_Path', 'stage_path'),
            'aci': configParser.get('ACI_Urls', 'dev'),
            'base_vault_path': configParser.get('VAULT_Path', 'base_path')
        }
        configDict['qa'] = {
            'ims': configParser.get('IMS_Urls', 'qa'),
            'ipaas': configParser.get('IPAAS_Urls', 'qa'),
            'path': configParser.get('VAULT_Path', 'stage_path'),
            'aci': configParser.get('ACI_Urls', 'qa'),
            'base_vault_path': configParser.get('VAULT_Path', 'base_path')
        }
        configDict['prod'] = {
            'cerebrourl': configParser.get('Cerebro_Urls', 'prod'),
            'ims': configParser.get('IMS_Urls', 'prod'),
            'ipaas': configParser.get('IPAAS_Urls', 'prod'),
            'path': configParser.get('VAULT_Path', 'prod_path'),
            'aci': configParser.get('ACI_Urls', 'prod'),
            'base_vault_path': configParser.get('VAULT_Path', 'base_path')
        }
        configDict['nds'] = {
            'ims': configParser.get('IMS_Urls', 'prod'),
            'path': configParser.get('VAULT_Path', 'nds_path'),
            'base_vault_path': configParser.get('VAULT_Path', 'base_path')
        }
        return configDict[env]
