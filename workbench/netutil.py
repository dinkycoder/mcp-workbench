"""Small networking helpers shared by the server, the UI and the tests."""

from __future__ import annotations

import ipaddress
import socket
import sys


def is_loopback(host: str) -> bool:
    """Return True if ``host`` only accepts connections from this machine.

    ``localhost`` and any address in 127.0.0.0/8 or ``::1`` count as loopback.
    Anything else (``0.0.0.0``, a LAN IP, a hostname) is reachable by other
    machines, which matters because week 1 has no authentication.
    """
    if host.lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(host.strip("[]")).is_loopback
    except ValueError:
        return False


def warn_if_exposed(host: str, what: str) -> None:
    """Print a loud warning to **stderr** when binding to a non-loopback address.

    stderr, never stdout: on the stdio transport stdout belongs to the
    protocol, and a stray line there would corrupt the JSON-RPC stream.
    """
    if not is_loopback(host):
        bar = "!" * 72
        print(
            f"{bar}\n"
            f"WARNING: {what} is listening on {host}, which other machines can reach.\n"
            "MCP Workbench week 1 has NO authentication: anyone who can reach this\n"
            "address can call its tools. Bind to 127.0.0.1 unless you are on a\n"
            f"trusted, isolated network.\n{bar}",
            file=sys.stderr,
            flush=True,
        )


def find_free_port(host: str = "127.0.0.1") -> int:
    """Ask the OS for a currently unused TCP port (used by tests and the UI)."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind((host, 0))
        return int(sock.getsockname()[1])


def find_free_ports(count: int, host: str = "127.0.0.1") -> list[int]:
    """``count`` different unused ports. All sockets stay open until every port
    is chosen, so the OS cannot hand out the same port twice (calling
    ``find_free_port`` in a loop can)."""
    socks = [socket.socket(socket.AF_INET, socket.SOCK_STREAM) for _ in range(count)]
    try:
        for sock in socks:
            sock.bind((host, 0))
        return [int(sock.getsockname()[1]) for sock in socks]
    finally:
        for sock in socks:
            sock.close()


def port_is_open(host: str, port: int, timeout: float = 0.2) -> bool:
    """Return True if something is accepting TCP connections on host:port."""
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False
