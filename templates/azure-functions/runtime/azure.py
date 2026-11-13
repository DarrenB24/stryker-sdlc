"""The services a handler's Context uses, on real Azure: Service Bus, Cosmos DB, Blob Storage and Key Vault through the
function app's managed identity, Teams cards and email through webhook URLs kept in Key Vault, and Application
Insights through logging. Only function_app.py imports this module; tests never do. Shared infrastructure.

App settings (set by infra/main.bicep): SERVICEBUS_NAMESPACE, COSMOS_ENDPOINT, COSMOS_DATABASE, STORAGE_ACCOUNT_URL,
KEY_VAULT_URL. A Teams card to <to> posts to the webhook in the secret teams-webhook-<to> ('user:<email>' cards and
email go to the teams-webhook-direct and email-webhook flows with the recipient in the payload).
"""
from __future__ import annotations

import json
import logging
import os
import re
import urllib.request
import uuid
from datetime import datetime, timezone
from functools import cached_property
from typing import Any

from . import core

log = logging.getLogger('app')


class CosmosRecords:
    """The Records interface of runtime/local.py on a Cosmos DB container."""

    def __init__(self, container):
        self.c = container
        self.pk = container.read()['partitionKey']['paths'][0].lstrip('/')

    def _find(self, id: str) -> dict | None:
        found = list(self.c.query_items('SELECT * FROM c WHERE c.id = @id', parameters=[{'name': '@id', 'value': str(id)}],
                                        enable_cross_partition_query=True))
        return found[0] if found else None

    def create(self, item: dict) -> dict:
        from azure.cosmos.exceptions import CosmosResourceExistsError
        now = datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')
        item = {**item, 'id': str(item.get('id') or uuid.uuid4().hex), 'updatedAt': now}
        item.setdefault('createdAt', now)
        try:
            return self.c.create_item(item)
        except CosmosResourceExistsError:
            raise core.Conflict(f'{self.c.id} {item["id"]} already exists') from None

    def get(self, id: str) -> dict | None:
        return self._find(id)

    def all(self, **equals) -> list[dict]:
        where = ' AND '.join(f'c[{json.dumps(k)}] = @p{i}' for i, k in enumerate(equals)) or 'true'
        params = [{'name': f'@p{i}', 'value': v} for i, v in enumerate(equals.values())]
        return list(self.c.query_items(f'SELECT * FROM c WHERE {where}', parameters=params, enable_cross_partition_query=True))

    def update(self, id: str, patch: dict, *, etag: str | None = None) -> dict:
        from azure.core import MatchConditions
        from azure.cosmos.exceptions import CosmosAccessConditionFailedError
        item = self._find(id)
        if not item:
            raise core.NotFound(f'{self.c.id} {id} not found')
        if etag is not None and etag != item['_etag']:
            raise core.PreconditionFailed()
        item.update({k: v for k, v in patch.items() if k not in ('id', '_etag', 'createdAt')})
        item['updatedAt'] = datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')
        try:
            return self.c.replace_item(item['id'], item, etag=item['_etag'], match_condition=MatchConditions.IfNotModified)
        except CosmosAccessConditionFailedError:
            raise core.PreconditionFailed() from None

    def upsert(self, item: dict) -> dict:
        return self.update(item['id'], item) if item.get('id') and self._find(item['id']) else self.create(item)

    def delete(self, id: str) -> bool:
        item = self._find(id)
        if not item:
            return False
        self.c.delete_item(item['id'], partition_key=item.get(self.pk))
        return True


class BlobFiles:
    def __init__(self, container):
        self.c = container

    def put(self, name: str, data: bytes, content_type: str = 'application/octet-stream') -> dict:
        import hashlib
        from azure.storage.blob import ContentSettings
        blob = self.c.upload_blob(name, data, overwrite=False, content_settings=ContentSettings(content_type=content_type))
        return {'url': blob.url, 'sha256': hashlib.sha256(data).hexdigest(), 'size': len(data)}

    def get(self, name: str) -> bytes | None:
        from azure.core.exceptions import ResourceNotFoundError
        try:
            return self.c.download_blob(name).readall()
        except ResourceNotFoundError:
            return None


class AzureServices:
    @cached_property
    def credential(self):
        from azure.identity import DefaultAzureCredential
        return DefaultAzureCredential()

    @cached_property
    def _cosmos(self):
        from azure.cosmos import CosmosClient
        return CosmosClient(os.environ['COSMOS_ENDPOINT'], credential=self.credential).get_database_client(os.environ['COSMOS_DATABASE'])

    @cached_property
    def _servicebus(self):
        from azure.servicebus import ServiceBusClient
        return ServiceBusClient(os.environ['SERVICEBUS_NAMESPACE'], credential=self.credential)

    @cached_property
    def _blobs(self):
        from azure.storage.blob import BlobServiceClient
        return BlobServiceClient(os.environ['STORAGE_ACCOUNT_URL'], credential=self.credential)

    @cached_property
    def _vault(self):
        from azure.keyvault.secrets import SecretClient
        return SecretClient(os.environ['KEY_VAULT_URL'], credential=self.credential)

    def records(self, container: str) -> CosmosRecords:
        return CosmosRecords(self._cosmos.get_container_client(container))

    def files(self, container: str) -> BlobFiles:
        return BlobFiles(self._blobs.get_container_client(container))

    def send(self, queue: str, body: Any, *, message_id: str = '', at: datetime | None = None) -> None:
        from azure.servicebus import ServiceBusMessage
        message = ServiceBusMessage(json.dumps(body, default=core._default), message_id=message_id or uuid.uuid4().hex,
                                    content_type='application/json')
        with self._servicebus.get_queue_sender(queue) as sender:
            if at:
                sender.schedule_messages(message, at)
            else:
                sender.send_messages(message)

    def _post(self, secret: str, payload: dict) -> None:
        url = self.secret(secret)
        if not url:
            log.warning('No %s secret: nothing posted', secret)
            return
        request = urllib.request.Request(url, json.dumps(payload).encode(), {'content-type': 'application/json'})
        urllib.request.urlopen(request, timeout=10).read()

    def notify(self, to: str, card: dict) -> None:
        attachment = {'contentType': 'application/vnd.microsoft.card.adaptive', 'content': card}
        if to.startswith('user:'):
            self._post('teams-webhook-direct', {'recipient': to[5:], 'attachments': [attachment]})
        else:
            self._post('teams-webhook-' + re.sub(r'[^a-z0-9-]+', '-', to.lower()), {'type': 'message', 'attachments': [attachment]})

    def email(self, to: str, subject: str, text: str) -> None:
        self._post('email-webhook', {'to': to, 'subject': subject, 'text': text})

    def alert(self, message: str, **fields) -> None:
        log.error(message, extra={'custom_dimensions': {'alert': True, **fields}})

    def log(self, message: str, **fields) -> None:
        log.info(message, extra={'custom_dimensions': fields})

    def now(self) -> datetime:
        return datetime.now(timezone.utc)

    def setting(self, name: str, default: str | None = None) -> str | None:
        return os.environ.get(name, default)

    def secret(self, name: str) -> str | None:
        from azure.core.exceptions import ResourceNotFoundError
        try:
            return self._vault.get_secret(name).value
        except ResourceNotFoundError:
            return None
