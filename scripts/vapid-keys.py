#!/usr/bin/env python3
"""Print a fresh Web Push VAPID key pair for the administrator."""
import base64

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec


def encode(value):
    return base64.urlsafe_b64encode(value).decode().rstrip('=')


def main():
    key = ec.generate_private_key(ec.SECP256R1())
    public = key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    print(f'WEB_PUSH_VAPID_PUBLIC={encode(public)}')
    print(f'WEB_PUSH_VAPID_PRIVATE={encode(key.private_numbers().private_value.to_bytes(32, "big"))}')


if __name__ == '__main__':
    main()
