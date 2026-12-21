"""Shared helpers for the PHP rig: the .env, front addresses, one HTTPS request."""
import base64
import http.client
import os
import socket
import ssl

HERE = os.path.dirname(os.path.abspath(__file__))
SITES = {"wp": "wp.localhost", "joomla": "joomla.localhost"}
FRONTS = {"nginx-a": 18451, "nginx-b": 18452, "nginx-broken": 18453, "slot": 18454}


def load_env():
    env = {}
    with open(os.path.join(HERE, ".env")) as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                env[k] = v
    return env


def front_addr(spec):
    """A front name from FRONTS, or HOST:PORT."""
    if spec in FRONTS:
        return "127.0.0.1", FRONTS[spec]
    host, _, port = spec.rpartition(":")
    if not host or not port.isdigit():
        raise SystemExit(f"unknown front {spec!r}: use one of {', '.join(FRONTS)} or HOST:PORT")
    return host, int(port)


def basic(user, password):
    return "Basic " + base64.b64encode(f"{user}:{password}".encode()).decode()


class Response:
    def __init__(self, status, reason, headers, body):
        self.status, self.reason, self.headers, self.body = status, reason, headers, body

    def header(self, name):
        name = name.lower()
        for k, v in self.headers:
            if k.lower() == name:
                return v
        return None

    def all(self, name):
        name = name.lower()
        return [v for k, v in self.headers if k.lower() == name]

    def text(self):
        return self.body.decode("utf-8", "replace")


def request(addr, site_host, method, target, headers=(), body=None, timeout=60):
    """One request on a fresh TLS connection to addr, with SNI and Host site_host.

    The certificate is the rig's own throwaway one, so it is not verified."""
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    raw = socket.create_connection(addr, timeout=timeout)
    sock = ctx.wrap_socket(raw, server_hostname=site_host)
    conn = http.client.HTTPConnection(site_host, timeout=timeout)
    conn.sock = sock
    try:
        conn.putrequest(method, target, skip_host=True, skip_accept_encoding=True)
        conn.putheader("Host", site_host)
        for k, v in headers:
            conn.putheader(k, v)
        if body is not None:
            conn.putheader("Content-Length", str(len(body)))
        conn.endheaders(body)
        r = conn.getresponse()
        data = r.read()
        return Response(r.status, r.reason, list(r.getheaders()), data)
    finally:
        conn.close()
