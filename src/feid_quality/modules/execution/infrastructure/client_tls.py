"""The TLS of a request (WB-16): the operating system's trust store, or none when a request turns verification off,
plus a client certificate (mTLS) when its environment has one. The certificate comes as the path to a .pem, .pfx or
.p12 file, or as the PEM itself; a PEM is written to a private temporary file only while it is loaded."""
from __future__ import annotations

import os
import ssl
import tempfile
from contextlib import contextmanager
from pathlib import Path

from feid_quality.platform.http.client import system_trust_context

from ..domain.http import TransportFailure


def _is_pem(value: str) -> bool:
    return value.lstrip().startswith('-----BEGIN')


@contextmanager
def _as_file(content: bytes):
    handle, path = tempfile.mkstemp(suffix='.pem')
    try:
        with os.fdopen(handle, 'wb') as out:
            out.write(content)
        yield path
    finally:
        Path(path).unlink(missing_ok=True)


def _pkcs12(path: str, password: str | None) -> tuple[bytes, bytes]:
    from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat, pkcs12
    key, cert, extra = pkcs12.load_key_and_certificates(Path(path).read_bytes(),
                                                        password.encode() if password else None)
    if cert is None or key is None:
        raise TransportFailure('ClientCertificate', 'El .pfx/.p12 no trae certificado y clave')
    chain = cert.public_bytes(Encoding.PEM) + b''.join(c.public_bytes(Encoding.PEM) for c in extra or [])
    return chain, key.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption())


def _load(context: ssl.SSLContext, cert: dict) -> None:
    value, key, password = cert['cert'].strip(), (cert.get('key') or '').strip(), cert.get('password') or None
    try:
        if not _is_pem(value) and Path(value).suffix.lower() in ('.pfx', '.p12'):
            chain, private = _pkcs12(value, password)
            with _as_file(chain + b'\n' + private) as both:
                context.load_cert_chain(both)
            return
        if _is_pem(value):
            with _as_file(value.encode() + (b'\n' + key.encode() if _is_pem(key) else b'')) as certfile:
                if key and not _is_pem(key):
                    context.load_cert_chain(certfile, key, password)
                else:
                    context.load_cert_chain(certfile, password=password)
            return
        if not Path(value).is_file():
            raise TransportFailure('ClientCertificate', f'No se encontró el archivo del certificado de cliente: {value}')
        if key and _is_pem(key):
            with _as_file(key.encode()) as keyfile:
                context.load_cert_chain(value, keyfile, password)
        else:
            context.load_cert_chain(value, key or None, password)
    except TransportFailure:
        raise
    except (ssl.SSLError, OSError, ValueError) as exc:
        raise TransportFailure('ClientCertificate', f'No se pudo cargar el certificado de cliente: {exc}') from exc


def tls_context(verify: bool, cert: dict | None):
    """What the client takes as `verify`: the system's trust store (or no check), with the client certificate."""
    if cert is None:
        return system_trust_context() if verify else False
    if verify:
        context = system_trust_context()
    else:
        context = ssl.create_default_context()
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
    _load(context, cert)
    return context
