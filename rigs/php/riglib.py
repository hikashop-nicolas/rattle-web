"""Shared helpers for the PHP rig: the .env, front addresses, one HTTPS request (HTTP/1.1 or HTTP/2)."""
import base64
import http.client
import os
import socket
import ssl

HERE = os.path.dirname(os.path.abspath(__file__))
SITES = {"wp": "wp.localhost", "joomla": "joomla.localhost",
         "www": "www.wp.localhost", "old": "old.wp.localhost"}
FRONTS = {"nginx-a": 18451, "nginx-b": 18452, "nginx-broken": 18453, "slot": 18454, "slot6": 18455}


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


def tls_socket(addr, site_host, alpn, timeout):
    """A TLS connection to addr with SNI site_host, offering one ALPN protocol.

    The certificate is the rig's own throwaway one, so it is not verified."""
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    ctx.set_alpn_protocols([alpn])
    raw = socket.create_connection(addr, timeout=timeout)
    try:
        return ctx.wrap_socket(raw, server_hostname=site_host)
    except BaseException:
        raw.close()
        raise


def request(addr, site_host, method, target, headers=(), body=None, timeout=60, proto="h1", host=None):
    """One request on a fresh TLS connection to addr, with SNI site_host.

    Host (HTTP/1.1) or :authority (HTTP/2) is host, by default site_host."""
    if proto == "h2":
        return request_h2(addr, site_host, method, target, headers, body, timeout, host or site_host)
    sock = tls_socket(addr, site_host, "http/1.1", timeout)
    conn = http.client.HTTPConnection(site_host, timeout=timeout)
    conn.sock = sock
    try:
        conn.putrequest(method, target, skip_host=True, skip_accept_encoding=True)
        conn.putheader("Host", host or site_host)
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


def request_h2(addr, site_host, method, target, headers, body, timeout, authority):
    """The same request over HTTP/2 (RFC 9113): one stream on a fresh connection, ALPN h2.

    Needs the h2 package (requirements.txt, installed in .venv by ./rig.sh up). Field names go
    lowercase, as HTTP/2 requires; the reply has no reason phrase."""
    import h2.config
    import h2.connection
    import h2.events
    import h2.settings

    sock = tls_socket(addr, site_host, "h2", timeout)
    try:
        if sock.selected_alpn_protocol() != "h2":
            raise OSError(f"ALPN: the front chose {sock.selected_alpn_protocol()!r}, not h2")
        conn = h2.connection.H2Connection(h2.config.H2Configuration(client_side=True, header_encoding=None))
        conn.initiate_connection()
        # A large window, so replies of several MB flow without waiting on our updates.
        conn.update_settings({h2.settings.SettingCodes.INITIAL_WINDOW_SIZE: 1 << 24})
        conn.increment_flow_control_window((1 << 24) - 65535)
        sock.sendall(conn.data_to_send())
        fields = [(b":method", method.encode()), (b":scheme", b"https"), (b":authority", authority.encode()),
                  (b":path", target.encode())]
        fields += [(k.lower().encode(), v.encode("latin-1")) for k, v in headers]
        if body is not None:
            fields.append((b"content-length", str(len(body)).encode()))
        sid = conn.get_next_available_stream_id()
        conn.send_headers(sid, fields, end_stream=body is None)
        sock.sendall(conn.data_to_send())
        pending = memoryview(body) if body is not None else None
        status, rh, data, done = None, [], bytearray(), False
        while not done:
            # Send what the windows allow of the request body, then wait for the server.
            while pending is not None and len(pending):
                n = min(len(pending), conn.local_flow_control_window(sid), conn.max_outbound_frame_size)
                if n <= 0:
                    break
                conn.send_data(sid, bytes(pending[:n]))
                pending = pending[n:]
            if pending is not None and not len(pending):
                conn.end_stream(sid)
                pending = None
            out = conn.data_to_send()
            if out:
                sock.sendall(out)
            chunk = sock.recv(65536)
            if not chunk:
                raise OSError("connection closed before the reply ended")
            for ev in conn.receive_data(chunk):
                if isinstance(ev, h2.events.ResponseReceived) and ev.stream_id == sid:
                    for k, v in ev.headers:
                        if k == b":status":
                            status = int(v)
                        else:
                            rh.append((k.decode("latin-1"), v.decode("latin-1")))
                elif isinstance(ev, h2.events.InformationalResponseReceived):
                    pass
                elif isinstance(ev, h2.events.DataReceived) and ev.stream_id == sid:
                    data += ev.data
                    conn.acknowledge_received_data(ev.flow_controlled_length, sid)
                elif isinstance(ev, h2.events.StreamEnded) and ev.stream_id == sid:
                    done = True
                elif isinstance(ev, h2.events.StreamReset) and ev.stream_id == sid:
                    raise OSError(f"stream reset, error code {ev.error_code}")
                elif isinstance(ev, h2.events.ConnectionTerminated):
                    if not done:
                        raise OSError(f"GOAWAY, error code {ev.error_code}")
        try:
            conn.close_connection()
            sock.sendall(conn.data_to_send())
        except OSError:
            pass
        return Response(status, "", rh, bytes(data))
    finally:
        sock.close()
