"""Network safety checks used before every inspection fetch."""

import ipaddress
import socket
from urllib.parse import urlparse


USER_AGENT = "CodeCelixLeadFinderInspector/1.0 (+https://codecelix.com)"


def validate_url(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("website URL must use http or https")
    host = parsed.hostname.lower().rstrip(".")
    try:
        addresses = {item[4][0] for item in socket.getaddrinfo(host, None)}
    except socket.gaierror as exc:
        raise ValueError("website hostname could not be resolved") from exc
    for address in addresses:
        ip = ipaddress.ip_address(address)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            raise ValueError("website resolves to a private or reserved address")
