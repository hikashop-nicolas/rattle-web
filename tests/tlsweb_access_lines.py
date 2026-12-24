"""allow, deny and header lines read at start (ACCESS-PLAN.md A1, A2, A8, H1, H2, H3, H5, H6): each good line starts tlsweb, each bad one
stops it with exit code 27, its line and the reason.

Writes /config/rattle.conf, so run it only in a throwaway Linux container: see tests/tlsweb_hosts_sites.py.
"""
import os, subprocess, sys, time

BIN = sys.argv[1]
assert os.path.exists("/.dockerenv") or os.environ.get("RATTLE_THROWAWAY") == "1", "run in a throwaway container"
os.makedirs("/srv/site", exist_ok=True); os.makedirs("/srv/a", exist_ok=True); os.makedirs("/config", exist_ok=True)
fail = 0

def start(conf):
    """(exit code or None while it runs, stderr)"""
    with open("/config/rattle.conf", "wb") as f: f.write(conf if isinstance(conf, bytes) else conf.encode())
    p = subprocess.Popen([BIN], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    try: _, e = p.communicate(timeout=.25); return p.returncode, e
    except subprocess.TimeoutExpired: p.kill(); return None, p.communicate()[1]

def check(name, ok, detail=""):
    global fail
    fail |= not ok
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f" {detail}"), flush=True)

def good(*lines):
    r = start("root /srv/site\n" + "\n".join(lines) + "\n"); check("taken: " + " | ".join(l[:70] for l in lines), r[0] is None, r)

def bad(why, *lines, at=None):
    r = start(b"root /srv/site\n" + b"\n".join(l if isinstance(l, bytes) else l.encode() for l in lines) + b"\n")
    want = b"rattle.conf:%d: %s\n" % (at or len(lines) + 1, why.encode())
    check("refused: " + " | ".join(str(l)[:70] for l in lines), r[0] == 27 and want in r[1], (r, want))

# ---- the lines of "What sites need" ----
good("allow /wp-admin/* 203.0.113.0/24", "allow /wp-login.php 203.0.113.0/24", "allow /wp-admin/admin-ajax.php all", "deny /xmlrpc.php",
     "deny /administrator/logs/*", "deny /* 198.51.100.7", "allow /* 203.0.113.0/24", "header X-Frame-Options SAMEORIGIN",
     "header /wp-content/* Cache-Control max-age=2592000", "header *.svg Content-Security-Policy script-src 'none'",
     "header Strict-Transport-Security max-age=31536000", "host a.example.com", "root /srv/a", "deny /xmlrpc.php", "header X-Frame-Options DENY")

# ---- who ----
for w in ("0.0.0.0", "255.255.255.255", "1.2.3.4 5.6.7.8 10.0.0.0/8", "0.0.0.0/0", "128.0.0.0/1", "10.0.0.2/31", "10.0.0.255/32", "10.20.128.0/17", "all"): good("allow /x " + w)
who = "allow and deny: who is all, an address or a range: 203.0.113.0/24, 2001:db8::/32"
for w in ("1.2.3", "1.2.3.4.5", "1.2.3.256", "01.2.3.4", "1.2.3.04", "1.2.3.", ".1.2.3", "1..2.3", "1.2.3.4x", "0x1.2.3.4", "1.2.3.1000", "1234", "-1.2.3.4",
          "1.2.3.4/", "1.2.3.4/33", "1.2.3.0/024", "1.2.3.0/08", "1.2.3.0/x", "1.2.3.0/2/4", "/24", "example.com", "ALL", "all/0", "1.2.3.4,5.6.7.8", "999999999999999999999.0.0.1"):
    bad(who, "allow /x " + w); bad(who, "deny /x 9.9.9.9 " + w)
for w in ("::1", "::", "::/0", "2001:db8::/32", "2001:DB8::a:b", "2001:db8:1:2:3:4:5:6", "fe80::/10", "2001:db8:0:8000::/49", "2001:db8::1/128", 
          "::fffe:0:0/95", "64:ff9b::/96", "1.2.3.4 2001:db8::/32 10.0.0.0/8 ::1"): good("allow /x " + w); good("deny /x " + w)
for w in (":::", ":1", "1:", "2001:db8:::1", "2001::db8::1", "1:2:3:4:5:6:7", "1:2:3:4:5:6:7:8:9", "1:2:3:4:5:6:7::8", "12345::", "2001:db8::g", "2001:db8::/129", "2001:db8::/", "2001:db8::/032",
          "2001:db8::/1000", "[::1]", "[2001:db8::1]:443", "fe80::1%eth0", "/::1", "::/0/0"): bad(who, "allow /x " + w); bad(who, "deny /x 9.9.9.9 " + w)
for w in ("::ffff:1.2.3.4", "::ffff:102:304", "0:0:0:0:0:FFFF:102:304", "::ffff:0:0/96", "::1.2.3.4", "64:ff9b::1.2.3.4", "1.2.3.4:80"):
    bad("allow and deny: write IPv4 as 203.0.113.7, not inside an IPv6 address", "allow /x " + w)
for w in ("2001:db8::1/64", "2001:db8::/28", "::1/127", "::1/0", "8000::/0", "2001:db8:0:8000::/48"): bad("allow and deny: the range has bits set after its prefix", "deny /x " + w)
for w in ("10.0.0.1/24", "128.0.0.1/1", "10.0.0.3/31", "1.2.3.4/0", "10.20.64.0/17"): bad("allow and deny: the range has bits set after its prefix", "deny /x " + w)
bad("allow: all stands alone", "allow /x all 1.2.3.4"); bad("allow: all stands alone", "allow /x 1.2.3.4 all")
for l in ("deny /x all", "deny /x 1.2.3.4 all"): bad("deny: to refuse everybody, give the address alone", l)
bad("allow: expected an address and who may ask for it", "allow"); bad("allow: expected an address and who may ask for it", "allow /x")
bad("deny: expected an address, then nobody or who may not ask for it", "deny")

# ---- the address ----
for p in ("x", "*", "/a*", "/*/b", "/a?b", "/a#b", "/../x", "/a/../x", "/.git", "/a//b", "/a//*", "/%zz", "/%2e%2e/x", "http://a/x", "/" + "a" * 1024):
    bad("allow and deny: the address is an absolute path without a query, /* only at its end", "deny " + p)
good("deny /a%20b", "deny /", "deny /*", "deny /a/", "deny /a/*")
twice = "allow and deny: address given twice in a site"
bad(twice, "deny /x", "allow /x 1.2.3.4"); bad(twice, "allow /x 1.2.3.4", "deny /%78"); bad(twice, "deny /x", "deny /x/"); bad(twice, "allow /x/* all", "deny /x/*")
good("deny /x", "deny /x 1.2.3.4", "deny /x 5.6.7.8", "deny /x/*", "deny /X")
good("deny /x", "host a.example.com", "root /srv/a", "allow /x all")

# ---- fields ----
need = "header: expected a name and a value, after an optional address or *.EXT"
for l in ("header", "header X-A", "header /x X-A", "header *.svg X-A", "header /x"): bad(need, l)
for p in ("*", "*.", "*svg", "*.tar.gz", "*.a/b", "/a*", "/a?b", "/.x", "*/x"):
    bad("header: the address is an absolute path without a query, /* only at its end, or *.EXT", f"header {p} X-A b")
for n in ("X-A:", "X A:", "\u00e9", "X(A)", "\"X\"", "X@A"):
    if " " not in n: bad("header: the name has a character no field name has", f"header {n} b")
for n in ("Connection", "Keep-Alive", "Proxy-Connection", "Transfer-Encoding", "TE", "Trailer", "Upgrade", "Content-Length", "content-type", "CONTENT-ENCODING",
          "Content-Range", "Accept-Ranges", "Vary", "ETag", "Last-Modified", "Date", "Location", "Allow", "Status", "Set-Cookie", "WWW-Authenticate", "X-Accel-Redirect", "x-accel-"):
    bad("header: this field is the server's to send", f"header {n} b"); bad("header: this field is the server's to send", f"header /x {n} b")
for v in ("caf\u00e9", b"a\x01b", b"a\x7fb", b"a\rb", b"a\0b"):
    bad("header: the value has a character other than printable ASCII, space and tab", b"header X-A " + (v if isinstance(v, bytes) else v.encode()))
good("header X-A a  b\tc ", "header X-B b\r", "\theader  /x \t X-A  'none'; \"b\" # not a comment", "header *.SVG X-A 1", "header *.png X-A 1", "header Server me", "header X-Accel b")
sts = "header: Strict-Transport-Security is for the whole site: max-age=N, then ; includeSubDomains and ; preload if wanted"
for v in ("max-age=", "max-age=x", "max-age=12345678901", "max-age=1;", "max-age=1;includeSubDomains", "max-age=1; preload; includeSubDomains", "MAX-AGE=1", "includeSubDomains", "max-age=1 "[:-1] + " x"):
    bad(sts, "header Strict-Transport-Security " + v)
for p in ("/x", "/x/*", "*.svg"): bad(sts, f"header {p} strict-transport-security max-age=1")
for v in ("max-age=0", "max-age=1234567890", "max-age=1; includeSubDomains", "max-age=1; preload", "max-age=1; includeSubDomains; preload"):
    good("header Strict-Transport-Security " + v); good("header /* Strict-Transport-Security " + v)
bad("header: X-Content-Type-Options is nosniff or absent", "header X-Content-Type-Options sniff"); good("header /x X-Content-Type-Options nosniff")
two = "header: field given twice for the same address in a site"
for a, b in (("X-A 1", "x-a 2"), ("X-A 1", "/* X-A 2"), ("/x X-A 1", "/x/ X-A 2"), ("/x/* X-A 1", "/%78/* X-A 2"), ("*.svg X-A 1", "*.SVG X-A 2")): bad(two, "header " + a, "header " + b)
good("header X-A 1", "header /x X-A 1", "header /x/* X-A 1", "header *.svg X-A 1", "header /x X-B 1", "host a.example.com", "root /srv/a", "header X-A 1")
big = "header: the fields of a site take more than 8192 bytes"
good("header X-A " + "v" * 8181); bad(big, "header X-A " + "v" * 8182)
good(*["header X-%02d %s" % (i, "v" * 500) for i in range(16)]); bad(big, *["header X-%02d %s" % (i, "v" * 500) for i in range(17)])
os.remove("/config/rattle.conf")
sys.exit(fail)
