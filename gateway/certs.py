"""Device identity: self-signed cert, fingerprint, change detection."""

from __future__ import annotations

import datetime
import hashlib
import ipaddress
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

from gateway.config import data_dir, instance_id, lan_addresses

CERT_FILE = "gateway-cert.pem"
KEY_FILE = "gateway-key.pem"
FP_FILE = "cert_fingerprint"


def cert_paths() -> tuple[Path, Path]:
    return data_dir() / CERT_FILE, data_dir() / KEY_FILE


def fingerprint_of(cert_pem: bytes) -> str:
    cert = x509.load_pem_x509_certificate(cert_pem)
    return hashlib.sha256(cert.public_bytes(serialization.Encoding.DER)).hexdigest()


def generate_identity() -> tuple[bytes, bytes, str]:
    """Create a self-signed cert for the LAN IPs. Returns (cert_pem, key_pem, fingerprint)."""
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    names = [x509.DNSName("ownex-gateway.local")]
    for ip in lan_addresses():
        try:
            names.append(x509.IPAddress(ipaddress.ip_address(ip)))
        except ValueError:
            continue
    now = datetime.datetime.now(datetime.UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, f"ownex-gateway-{instance_id()}")]))
        .issuer_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, f"ownex-gateway-{instance_id()}")]))
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(minutes=5))
        .not_valid_after(now + datetime.timedelta(days=825))
        .add_extension(x509.SubjectAlternativeName(names), critical=False)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .sign(key, hashes.SHA256())
    )
    cert_pem = cert.public_bytes(serialization.Encoding.PEM)
    key_pem = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.TraditionalOpenSSL,
        serialization.NoEncryption(),
    )
    return cert_pem, key_pem, fingerprint_of(cert_pem)


def ensure_identity() -> dict:
    """Return cert paths + fingerprint, generating on first run.

    If the cert files were replaced externally the fingerprint changes —
    clients must re-pin (change detection is the fingerprint itself).
    """
    cert_path, key_path = cert_paths()
    fp_path = data_dir() / FP_FILE
    if cert_path.exists() and key_path.exists():
        cert_pem = cert_path.read_bytes()
        fp = fingerprint_of(cert_pem)
        fp_path.write_text(fp)
        return {"cert": str(cert_path), "key": str(key_path), "fingerprint": fp}
    cert_pem, key_pem, fp = generate_identity()
    cert_path.write_bytes(cert_pem)
    key_path.write_bytes(key_pem)
    fp_path.write_text(fp)
    return {"cert": str(cert_path), "key": str(key_path), "fingerprint": fp}


def current_fingerprint() -> str:
    cert_path, _ = cert_paths()
    if not cert_path.exists():
        return ""
    return fingerprint_of(cert_path.read_bytes())
