"""HTTPS in the network, with a certificate of our own.

CalHarness is a small authority: it signs the certificate that it uses. A device trusts that authority once, and then also every certificate that follows,
for a new address or when the old one runs out. The authority can only sign for private addresses and the names of this computer, so nobody can use its key
to pass off another site. Both keys stay in the data folder and are never given out."""

from __future__ import annotations

import datetime
import ipaddress
import os
import socket
from dataclasses import dataclass
from pathlib import Path

from cryptography import x509
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

PRIVATE = (
    "10.0.0.0/8",
    "172.16.0.0/12",
    "192.168.0.0/16",
    "100.64.0.0/10",
    "169.254.0.0/16",
    "127.0.0.0/8",
    "::1/128",
    "fc00::/7",
    "fe80::/10",
)  # 100.64: Tailscale and the like.
ENDINGS = ("localhost", "local", "lan", "home", "internal", "home.arpa")
YEARS, DAYS, EARLY = (
    10,
    397,
    30,
)  # Of the authority, of the certificate, and how many days before its end there is a new one.


@dataclass
class Used:
    cert: Path
    key: Path
    authority: Path | None  # None with files of the user's own.
    fingerprint: str = ""
    new: bool = False  # Every device has to trust it (again).


def names(host: str, addresses: list[str], more: list[str]) -> list[str]:
    computer = socket.gethostname().lower()
    return list(
        dict.fromkeys(
            [
                "localhost",
                "127.0.0.1",
                computer,
                *([] if "." in computer else [f"{computer}.local"]),
                *([] if host in ("0.0.0.0", "127.0.0.1") else [host]),
                *addresses,
                *more,
            ]
        )
    )


def _address(name: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    try:
        return ipaddress.ip_address(name)
    except ValueError:
        return None


def _now() -> datetime.datetime:
    return datetime.datetime.now(datetime.UTC).replace(microsecond=0)


def _allowed(names: list[str]) -> set[str]:
    """What the authority may sign: always the private addresses, and besides those what is asked for now."""
    private = [ipaddress.ip_network(n) for n in PRIVATE]
    out = {*PRIVATE, *ENDINGS}
    for name in names:
        if at := _address(name):
            if not any(at in n for n in private if n.version == at.version):
                out.add(str(ipaddress.ip_network(at)))
        elif not any(name == e or name.endswith(f".{e}") for e in ENDINGS):
            out.add(name)
    return out


def _general(name: str) -> x509.GeneralName:
    if "/" in name:
        return x509.IPAddress(ipaddress.ip_network(name))
    return x509.IPAddress(at) if (at := _address(name)) else x509.DNSName(name)


def _write(path: Path, data: bytes, secret: bool = False) -> None:
    part = path.with_suffix(".part")
    part.unlink(missing_ok=True)
    with open(os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600 if secret else 0o644), "wb") as file:
        file.write(data)
    os.replace(part, path)


def _keep(path: Path, key: ec.EllipticCurvePrivateKey, cert: x509.Certificate) -> None:
    _write(
        path.with_suffix(".key"),
        key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()),
        secret=True,
    )
    _write(path, cert.public_bytes(serialization.Encoding.PEM))


def _read(path: Path) -> tuple[ec.EllipticCurvePrivateKey, x509.Certificate] | None:
    """None if one of them is missing or broken, or they do not belong together."""
    try:
        key = serialization.load_pem_private_key(path.with_suffix(".key").read_bytes(), None)
        cert = x509.load_pem_x509_certificate(path.read_bytes())
    except (OSError, ValueError):
        return None
    return (key, cert) if key.public_key() == cert.public_key() else None


def _build(subject: str, key: ec.EllipticCurvePrivateKey, by: x509.Name, days: int) -> x509.CertificateBuilder:
    now = _now()
    return (
        x509.CertificateBuilder()
        .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, subject[:64])]))
        .issuer_name(by)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(days=1))
        .not_valid_after(now + datetime.timedelta(days=days))
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), False)
    )


def _usage(**on: bool) -> x509.KeyUsage:
    return x509.KeyUsage(
        **{
            **dict.fromkeys(
                (
                    "digital_signature",
                    "content_commitment",
                    "key_encipherment",
                    "data_encipherment",
                    "key_agreement",
                    "key_cert_sign",
                    "crl_sign",
                    "encipher_only",
                    "decipher_only",
                ),
                False,
            ),
            **on,
        }
    )


def _authority(path: Path, allowed: set[str]) -> tuple[ec.EllipticCurvePrivateKey, x509.Certificate, bool]:
    if found := _read(path):
        key, cert = found
        may = {
            str(g.value)
            for g in cert.extensions.get_extension_for_class(x509.NameConstraints).value.permitted_subtrees or []
        }
        if allowed <= may and cert.not_valid_after_utc > _now() + datetime.timedelta(days=DAYS):
            return key, cert, False
    key = ec.generate_private_key(ec.SECP256R1())
    subject = f"CalHarness on {socket.gethostname()}"
    builder = _build(subject, key, x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, subject[:64])]), YEARS * 365)
    cert = (
        builder.add_extension(x509.BasicConstraints(ca=True, path_length=0), True)
        .add_extension(_usage(key_cert_sign=True, crl_sign=True), True)
        .add_extension(x509.NameConstraints([_general(n) for n in sorted(allowed)], None), True)
        .sign(key, hashes.SHA256())
    )
    _keep(path, key, cert)
    return key, cert, True


def _still_good(path: Path, wanted: list[str], authority: x509.Certificate) -> bool:
    if not (found := _read(path)):
        return False
    cert = found[1]
    try:
        cert.verify_directly_issued_by(authority)
    except (ValueError, TypeError, InvalidSignature):
        return False
    has = {str(n.value) for n in cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value}
    return set(wanted) <= has and cert.not_valid_after_utc > _now() + datetime.timedelta(days=EARLY)


def ready(folder: Path, wanted: list[str]) -> Used:
    """What HTTPS is served with. Made when it is missing, runs out soon, or lacks one of these names and addresses."""
    folder.mkdir(parents=True, exist_ok=True)
    top, own = folder / "authority.crt", folder / "server.crt"
    key, authority, new = _authority(top, _allowed(wanted))
    if new or not _still_good(own, wanted, authority):
        mine = ec.generate_private_key(ec.SECP256R1())
        cert = (
            _build("CalHarness", mine, authority.subject, DAYS)
            .add_extension(x509.SubjectAlternativeName([_general(n) for n in wanted]), False)
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), True)
            .add_extension(_usage(digital_signature=True), True)
            .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), False)
            .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(key.public_key()), False)
            .sign(key, hashes.SHA256())
        )
        _keep(own, mine, cert)
    return Used(own, own.with_suffix(".key"), top, authority.fingerprint(hashes.SHA256()).hex(":").upper(), new)
