"""Which network addresses the server may fetch from when a workspace owner names the URL.

Only public ones, so an owner can't point Baithak at its own database, Redis or a cloud metadata
service (server-side request forgery, OWASP A10:2021).
"""

import ipaddress


def is_public(address: str) -> bool:
    try:
        ip = ipaddress.ip_address(address.split("%", 1)[0])
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return ip.is_global and not ip.is_multicast
