"""For the IPv6 tests (IPV6-PLAN.md): addresses on the loopback interface, and a program for which the kernel has no IPv6."""
import ctypes, fcntl, socket, struct

def add(*addrs):
    """Gives lo these IPv6 addresses; needs CAP_NET_ADMIN (docker run --network none --cap-add=NET_ADMIN)."""
    with socket.socket(socket.AF_INET6, socket.SOCK_DGRAM) as s:
        for a in addrs:
            try: fcntl.ioctl(s, 0x8916, struct.pack("16sIi", socket.inet_pton(socket.AF_INET6, a), 128, socket.if_nametoindex("lo")))
            except FileExistsError: pass

def refusing(err):
    """For subprocess's preexec_fn: socket(AF_INET6, ...) fails with this errno. EAFNOSUPPORT, 97, is a kernel without IPv6."""
    code = [(0x20, 0, 0, 0), (0x15, 0, 3, 41), (0x20, 0, 0, 16), (0x15, 0, 1, 10), (6, 0, 0, 0x00050000 | err), (6, 0, 0, 0x7fff0000)]
    prog = ctypes.create_string_buffer(b"".join(struct.pack("HBBI", *c) for c in code))
    libc = ctypes.CDLL(None, use_errno=True)
    def go():
        fprog = ctypes.create_string_buffer(struct.pack("HxxxxxxP", len(code), ctypes.addressof(prog)))
        if libc.prctl(38, 1, 0, 0, 0) or libc.prctl(22, 2, fprog, 0, 0): raise OSError(ctypes.get_errno(), "prctl")
    return go
