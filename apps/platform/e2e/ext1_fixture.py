"""Isolated webhook and push verification for the teaching stand."""
from hashlib import sha256
import hmac
import ipaddress
import os
from threading import Thread
from urllib.parse import urlsplit
from uuid import uuid4

import httpx
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import Depends, HTTPException
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from apps.api.external_access_models import Webhook, WebhookDelivery
from apps.api.models import Approval, Notification
from apps.api.security import db_session, require
from apps.api.services import external_http, external_push, external_webhooks

HOOK = 'receiver.ext1.test'
PUSH = 'fcm.googleapis.com'


def resolve(url):
    if url.host not in {HOOK, PUSH}:
        raise external_http.UnsafeEndpoint('Адрес вне учебного стенда')
    return [ipaddress.ip_address('1.1.1.1')]


def prepare(app, stop, *, with_push):
    if with_push:
        key = ec.generate_private_key(ec.SECP256R1())
        os.environ.update(
            WEB_PUSH_VAPID_PUBLIC=external_push.public_key(key),
            WEB_PUSH_VAPID_PRIVATE=external_push.encode(key.private_numbers().private_value.to_bytes(32, 'big')),
            WEB_PUSH_SUBJECT='mailto:ext1@example.test',
        )
    external_http.resolve = resolve
    engine = create_engine(os.environ['DATABASE_URL'])

    def receiver(request):
        if request.headers['Host'] == PUSH:
            return httpx.Response(201 if request.content == b'' and request.headers.get('TTL') == '300'
                                  and request.headers['Authorization'].startswith('vapid t=') else 400)
        if request.headers['Host'] != HOOK:
            return httpx.Response(404)
        with Session(engine) as db:
            secret = db.scalar(select(Webhook.secret).join(WebhookDelivery)
                               .where(WebhookDelivery.id == request.headers.get('X-SlimTeam-Delivery')))
        if secret is None:
            return httpx.Response(404)
        expected = 'sha256=' + hmac.new(secret.encode(), request.content, sha256).hexdigest()
        return httpx.Response(204 if hmac.compare_digest(expected, request.headers.get('X-SlimTeam-Signature', '')) else 400)

    @app.post('/__ext1/notice')
    def notice(user=Depends(require('team.write')), db=Depends(db_session)):
        if urlsplit(os.environ['DATABASE_URL']).hostname is not None:
            raise HTTPException(503)
        marker = str(uuid4())
        db.add(Approval(id=marker, tenant_id=user['tenant_id'], title='Учебное согласование EXT1',
                        requester=user['id'], requester_roles=user['roles'], template_id='ext1', route=['head']))
        db.add(Notification(id=marker, tenant_id=user['tenant_id'], kind='approval.waiting',
                            role='head', title='Учебное уведомление EXT1', object_ref=f'{marker}:0'))
        db.commit()
        return {'id': marker}

    def tick():
        try:
            with httpx.MockTransport(receiver) as transport:
                while not stop.wait(1):
                    external_webhooks.tick(engine, transport=transport)
                    if with_push:
                        external_push.tick(engine, transport=transport)
        finally:
            engine.dispose()

    return Thread(target=tick, daemon=True)
