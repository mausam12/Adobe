# created by: Ankit Agnihotri
# create date: 04/17/2023
# updated: 12/27/2024 - Jamsa
# description: Slack library

from slacker import Slacker
from vault import Vault

class SLACK:
    def __init__(self, user_name="Jarvis-MSIO", icon_emoji=":jarvisops:"):
        vault_path = 'secret/campaign/techops-secrets/tools/techops-tools/slack'
        vlib = Vault()
        vault_token = vlib.validate_vault_token()
        slack_key = vlib.read_vault_creds(vault_token,vault_path).json()['data']['key']

        self.slack = Slacker(slack_key)
        self.user_name = user_name
        self.icon_emoji = icon_emoji

    def post_slack_message(self, slack_channel, message, user_name=None, icon_emoji=None):
        user_name, icon_emoji = self.getUsernameEmoji(user_name, icon_emoji)
        post_response = self.slack.chat.post_message(slack_channel, text=str(message), username=user_name, icon_emoji=icon_emoji)
        return post_response

    def reply(self,slack_channel,message, thread_ts, user_name=None,icon_emoji=None):
        user_name, icon_emoji = self.getUsernameEmoji(user_name, icon_emoji)
        post_response = self.slack.chat.post_message(slack_channel, text=str(message), username=user_name, icon_emoji=icon_emoji, thread_ts=thread_ts, reply_broadcast=True)
        return post_response

    def getUsernameEmoji(self, user_name, icon_emoji):
        user_name = user_name if user_name is not None else self.user_name
        icon_emoji = icon_emoji if icon_emoji is not None else self.icon_emoji
        return user_name, icon_emoji
