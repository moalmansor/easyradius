"""The certificate of the web page: self-made, uploaded, or automatic from Let's Encrypt."""

import ipaddress
import socket
import ssl
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
from sqlalchemy.orm import Session

from . import helper, settings
from .config import config
from .errors import AppError

LIFETIME = timedelta(days=825)
RENEW_BEFORE = timedelta(days=30)


@dataclass(frozen=True)
class Shown:
    issuer: str
    valid_from: datetime
    valid_until: datetime
    fingerprint: str
    names: list[str]


def own_addresses() -> list[str]:
    """Addresses of this machine that others can use."""
    found = set()
    for family, probe in ((socket.AF_INET, "192.0.2.1"), (socket.AF_INET6, "2001:db8::1")):
        try:
            with socket.socket(family, socket.SOCK_DGRAM) as connection:
                connection.connect((probe, 9))  # chooses a route, sends nothing
                found.add(connection.getsockname()[0].split("%")[0])
        except OSError:  # no such network here, or no IPv6 at all
            continue
    return sorted(found)


def make_self_signed(names: list[str]) -> tuple[str, str]:
    # P-256 is what every browser accepts, and what public certificate authorities use, too.
    key = ec.generate_private_key(ec.SECP256R1())  # nosemgrep
    alternatives: list[x509.GeneralName] = []
    for name in dict.fromkeys(names):
        try:
            alternatives.append(x509.IPAddress(ipaddress.ip_address(name)))
        except ValueError:
            alternatives.append(x509.DNSName(name))
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "EasyRADIUS")])
    now = datetime.now(UTC)
    usage = x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH])
    certificate = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(hours=1))
        .not_valid_after(now + LIFETIME)
        .add_extension(x509.SubjectAlternativeName(alternatives), critical=False)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(usage, critical=False)
        .sign(key, hashes.SHA256())
    )
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    return certificate.public_bytes(serialization.Encoding.PEM).decode(), pem.decode()


def check_upload(certificate: str, key: str, now: datetime | None = None) -> None:
    now = now or datetime.now(UTC)
    try:
        chain = x509.load_pem_x509_certificates(certificate.encode())
    except ValueError as error:
        raise AppError("certificate_unreadable", field="certificate") from error
    try:
        private = serialization.load_pem_private_key(key.encode(), password=None)
    except TypeError as error:
        raise AppError("key_has_password", field="key") from error
    except ValueError as error:
        raise AppError("key_unreadable", field="key") from error
    form = (serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    if private.public_key().public_bytes(*form) != chain[0].public_key().public_bytes(*form):
        raise AppError("certificate_key_mismatch", field="key")
    if chain[0].not_valid_after_utc <= now:
        raise AppError("certificate_expired", field="certificate")
    if chain[0].not_valid_before_utc > now:
        raise AppError("certificate_not_yet_valid", field="certificate")
    if isinstance(private, rsa.RSAPrivateKey) and private.key_size < 2048:
        raise AppError("key_too_weak", field="key")


def _apply(mode: str, **data: str | None) -> None:
    answer = helper.ask("web_certificate", 150.0, mode=mode, **data)
    if answer.get("result") != "active":
        code = "lets_encrypt_failed" if mode == "lets_encrypt" else "change_not_applied"
        raise AppError(code, technical=answer.get("output"))


def use_self_signed(db: Session, name: str | None) -> None:
    public = config().server_address
    # The name and address of a container mean nothing to the people who open the page.
    machine = () if config().in_docker else (*own_addresses(), socket.gethostname().lower())
    names = [n for n in (name, public, *machine, "localhost") if n]
    certificate, key = make_self_signed(names)
    _apply(mode="self_signed", certificate=certificate, key=key)
    settings.save(db, "web_certificate", settings.WebCertificate(mode="self_signed", name=name))


def use_upload(db: Session, name: str | None, certificate: str, key: str) -> None:
    check_upload(certificate, key)
    _apply(mode="upload", certificate=certificate, key=key)
    settings.save(db, "web_certificate", settings.WebCertificate(mode="upload", name=name))


def use_lets_encrypt(db: Session, name: str, email: str | None) -> None:
    _apply(mode="lets_encrypt", name=name, email=email)
    settings.save(db, "web_certificate", settings.WebCertificate(mode="lets_encrypt", name=name, email=email))


def shown(name: str | None) -> Shown | None:
    """What a browser gets from our web server right now."""
    host, _, port = config().proxy_address.rpartition(":")
    context = ssl.create_default_context()
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE  # we only read it, we send nothing
    try:
        with (
            socket.create_connection((host, int(port)), timeout=3) as plain,
            context.wrap_socket(plain, server_hostname=name or "localhost") as secure,
        ):
            raw = secure.getpeercert(binary_form=True)
    except OSError, ValueError:
        return None
    if raw is None:
        return None
    certificate = x509.load_der_x509_certificate(raw)
    common = certificate.issuer.get_attributes_for_oid(NameOID.COMMON_NAME)
    try:
        extension = certificate.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
        names = [str(entry.value) for entry in extension]
    except x509.ExtensionNotFound:
        names = []
    return Shown(
        issuer=str(common[0].value) if common else certificate.issuer.rfc4514_string(),
        valid_from=certificate.not_valid_before_utc,
        valid_until=certificate.not_valid_after_utc,
        fingerprint=certificate.fingerprint(hashes.SHA256()).hex(":").upper(),
        names=names,
    )
