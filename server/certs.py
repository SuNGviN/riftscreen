# RiftScreen — second screen over your local network
# Copyright (C) 2026 SuNGviN
# SPDX-License-Identifier: MIT
"""Self-signed HTTPS certificate. Browsers only allow the H.264 decoder
(WebCodecs) on secure pages, so the server also listens on HTTPS."""
import datetime
import ipaddress
import logging
import os
import socket
import ssl
from pathlib import Path

log = logging.getLogger('riftscreen.certs')


DATA_DIR = None   # the window app points this at its portable "data" folder


def data_dir():
    if DATA_DIR is not None:
        Path(DATA_DIR).mkdir(parents=True, exist_ok=True)
        return Path(DATA_DIR)
    if os.name == 'nt':
        base = Path(os.environ.get('APPDATA') or Path.home()) / 'RiftScreen'
    else:
        base = Path.home() / '.riftscreen'
    base.mkdir(parents=True, exist_ok=True)
    return base


def _valid_until(cert):
    end = getattr(cert, 'not_valid_after_utc', None)
    if end is None:
        end = cert.not_valid_after.replace(tzinfo=datetime.timezone.utc)
    return end


def ensure_certificate(ips):
    """Return (cert_path, key_path) or raise RuntimeError with a readable reason."""
    try:
        from cryptography import x509
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import ec
        from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
    except ImportError:
        raise RuntimeError('the cryptography package is not installed')

    folder = data_dir()
    cert_path, key_path = folder / 'cert.pem', folder / 'key.pem'
    wanted_ips = {ipaddress.ip_address(ip) for ip in list(ips) + ['127.0.0.1']}
    now = datetime.datetime.now(datetime.timezone.utc)

    if cert_path.exists() and key_path.exists():
        try:
            cert = x509.load_pem_x509_certificate(cert_path.read_bytes())
            san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
            have_ips = set(san.get_values_for_type(x509.IPAddress))
            if _valid_until(cert) > now + datetime.timedelta(days=14) and wanted_ips <= have_ips:
                return cert_path, key_path
        except Exception as exc:
            log.debug('regenerating certificate: %s', exc)

    host = socket.gethostname()
    names = [x509.DNSName('localhost')]
    if host.isascii():
        names.append(x509.DNSName(host))
    names += [x509.IPAddress(ip) for ip in sorted(wanted_ips, key=str)]
    key = ec.generate_private_key(ec.SECP256R1())
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'RiftScreen')])
    cert = (x509.CertificateBuilder()
            .subject_name(subject).issuer_name(subject)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - datetime.timedelta(days=1))
            .not_valid_after(now + datetime.timedelta(days=397))
            .add_extension(x509.SubjectAlternativeName(names), critical=False)
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
            .sign(key, hashes.SHA256()))
    key_path.write_bytes(key.private_bytes(serialization.Encoding.PEM,
                                           serialization.PrivateFormat.PKCS8,
                                           serialization.NoEncryption()))
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    log.info('HTTPS certificate created: %s', cert_path)
    return cert_path, key_path


def ssl_context(ips):
    cert_path, key_path = ensure_certificate(ips)
    ctx = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
    ctx.load_cert_chain(str(cert_path), str(key_path))
    return ctx
