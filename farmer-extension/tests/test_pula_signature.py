"""A message signed as the Pula integration signs it, verified offline through the seeded key paths."""
import asyncio
import hashlib
import json
from pathlib import Path
import re
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import httpx
import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from openg2p_registry_core.helpers import PatternMatcher

from openg2p_registry_farmer_extension.ingestion_pipeline.signature import (
    InvalidPartnerSignature,
    verify_partner_signature,
)

SQL = (Path(__file__).resolve().parents[1]
       / 'src/openg2p_registry_farmer_extension/meta_data/registry-inbound-message-rules/incoming_model_key_paths.sql')
PM_URL = 'http://pm.test/v1'
SENDER = 'pula-partner'
KID = 'pula-key-1'
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
PUBLIC_PEM = KEY.public_key().public_bytes(
    serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode()


def key_paths():
    """The Pula key path row as the seed writes it."""
    row = re.search(r"\('pula_to_farmer_intake_key_path','pula_to_farmer_intake',"
                    r"'([^']*)','([^']*)','([^']*)','([^']*)'", SQL.read_text(encoding='utf-8')).groups()
    return SimpleNamespace(key_path_for_message_id=row[0], key_path_for_sender=row[1],
                           key_path_for_signature=row[2], key_path_for_signature_payload=row[3])


def pula_envelope(record, message_id='pula:ET-1:head:0:abc:1', sender=SENDER, key=KEY):
    """What the Pula integration posts, wrapped in {"body": ...} as the Partner API stores it."""
    message = {'search_response': [{'data': {
        'reg_type': 'Farmer', 'reg_record_type': 'Farmer', 'reg_records': [record]}}]}
    canonical = json.dumps(message, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()
    now = int(time.time())
    signature = jwt.encode({'iss': sender, 'iat': now, 'exp': now + 300, 'message_id': message_id,
                            'body_sha256': hashlib.sha256(canonical).hexdigest()},
                           key, algorithm='RS256', headers={'kid': KID})
    return {'body': {'signature': signature,
                     'header': {'message_id': message_id, 'sender_id': sender, 'signature_algorithm': 'RS256'},
                     'message': message}}


def key_api(request):
    if request.url.path != f'/v1/keys/{SENDER}/{KID}':
        return httpx.Response(404)
    return httpx.Response(200, json={'partner_id': SENDER, 'kid': KID, 'algorithm': 'RS256',
                                     'public_key': PUBLIC_PEM})


def verify(envelope, partner=SENDER):
    """Read the envelope by the seeded key paths, then verify it as the Partner API does."""
    sender, signature, payload = PatternMatcher().get_signature_pattern_path(key_paths(), envelope)
    assert sender == envelope['body']['header']['sender_id']
    client = httpx.AsyncClient
    with patch.object(httpx, 'AsyncClient',
                      lambda **kwargs: client(transport=httpx.MockTransport(key_api), **kwargs)):
        asyncio.run(verify_partner_signature(partner, signature, payload, envelope, PM_URL))


class PulaSignatureTests(unittest.TestCase):
    record = {'pula_id': 'ET-1', 'sections': {'farmer_identity': [{'pula_id': 'ET-1', 'import_source': 'PULA'}]}}

    def test_a_message_signed_as_pula_signs_it_is_accepted(self):
        verify(pula_envelope(self.record))

    def test_a_changed_record_is_refused(self):
        envelope = pula_envelope(self.record)
        envelope['body']['message']['search_response'][0]['data']['reg_records'][0]['pula_id'] = 'ET-2'
        with self.assertRaisesRegex(InvalidPartnerSignature, 'Invalid Farmer partner message signature'):
            verify(envelope)

    def test_a_signature_for_another_message_id_is_refused(self):
        envelope = pula_envelope(self.record)
        envelope['body']['header']['message_id'] = 'pula:ET-1:head:0:abc:2'
        with self.assertRaises(InvalidPartnerSignature):
            verify(envelope)

    def test_a_dci_header_without_the_signature_algorithm_is_refused(self):
        envelope = pula_envelope(self.record)
        del envelope['body']['header']['signature_algorithm']
        with self.assertRaises(InvalidPartnerSignature):
            verify(envelope)

    def test_another_key_or_sender_is_refused(self):
        other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        for envelope, partner in ((pula_envelope(self.record, key=other), SENDER),
                                  (pula_envelope(self.record, sender='other-partner'), 'other-partner')):
            with self.subTest(partner=partner), self.assertRaises(InvalidPartnerSignature):
                verify(envelope, partner)


if __name__ == '__main__':
    unittest.main()
