"""Password hashing of the people who sign in (CR-27), moved from the v1 `core` as it was."""
from __future__ import annotations

import base64
import copy
import csv
import hashlib
import hmac
import io
import json
import os
import re
import secrets
import unicodedata
import zipfile
from pathlib import Path
from urllib.parse import urlparse
import secrets as secrets_module

PBKDF2_ITERATIONS = 260_000


def hash_password(password):
    salt = secrets_module.token_bytes(16)
    digest = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), salt, PBKDF2_ITERATIONS)
    return f'pbkdf2_sha256${PBKDF2_ITERATIONS}${salt.hex()}${digest.hex()}'


def verify_password(password, stored):
    try:
        algo, iterations, salt_hex, hash_hex = (stored or '').split('$')
        if algo != 'pbkdf2_sha256':
            return False
        digest = hashlib.pbkdf2_hmac('sha256', (password or '').encode('utf-8'), bytes.fromhex(salt_hex), int(iterations))
        return hmac.compare_digest(digest.hex(), hash_hex)
    except (ValueError, AttributeError):
        return False
