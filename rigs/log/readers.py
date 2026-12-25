"""logrotate, fail2ban and GoAccess with the files of docs/running.md, on the log that make_log.py wrote. In a throwaway container, see check.sh."""
import glob, json, os, re, shutil, subprocess, sys, time
fail = 0
def check(name, ok, info=""):
    global fail; print("PASS" if ok else "FAIL", name, "" if ok else str(info)[:900], flush=True); fail |= not ok
def sh(c): return subprocess.run(c, shell=True, capture_output=True, text=True)
guide = open("/t/docs/running.md").read(); want = json.load(open("/in/expect.json"))
def block(path):
    m = re.search(re.escape("`%s`:" % path) + r"\n\n```\w*\n(.*?)```", guide, re.S); assert m, path; return m[1]
D = "/srv/rattle/logs"; os.makedirs(D); shutil.copy("/in/access.log", D); sh("chown -R 65532:65532 %s; chmod 750 %s; chmod 640 %s/*" % (D, D, D))
for p in ("/etc/logrotate.d/rattle", "/etc/fail2ban/filter.d/rattle-login.conf", "/etc/fail2ban/jail.d/rattle.conf"): open(p, "w").write(block(p))
print("the log: %(lines)d lines for %(requests)d requests, %(cut)d cut" % want)

# ---- GoAccess: the command of the guide, as JSON ----
cmd = re.search(r"^sudo (goaccess .*)$", guide, re.M)[1].replace("report.html", "/tmp/r.json"); r = sh(cmd + " >/dev/null"); g = json.load(open("/tmp/r.json"))["general"] if os.path.exists("/tmp/r.json") else {}
check("GoAccess reads every line", (g.get("valid_requests"), g.get("failed_requests")) == (want["lines"], 0), (r.stderr[-400:], g))
j = json.load(open("/tmp/r.json")) if g else {}; t = json.dumps(j); check("with the site, the status and the browser", all(x in t for x in ('"localhost"', '"302', "Firefox")) and j["requests"]["data"][0].get("avgts") is not None, t[:600])

# ---- fail2ban: the filter, then the jail with a firewall ----
sh("rm -f /etc/fail2ban/jail.d/defaults-debian.conf; iptables -N DOCKER-USER; ip6tables -N DOCKER-USER; mkdir -p /run/fail2ban")
r = sh("fail2ban-regex %s/access.log /etc/fail2ban/filter.d/rattle-login.conf" % D); m = re.search(r"Lines: (\d+) lines, \d+ ignored, (\d+) matched", r.stdout)
check("the filter finds the attempts only", m and (int(m[1]), int(m[2])) == (want["lines"], 12 * 3 + 5), r.stdout[-900:] + r.stderr[-300:])
check("and reads their time", re.search(r"\[%d\]" % want["lines"], r.stdout), r.stdout[-900:])
s = subprocess.Popen(["fail2ban-server", "-xf", "--logtarget", "/tmp/f2b.log", "start"], stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
for _ in range(60):
    time.sleep(.5); f = sh("iptables -S").stdout
    if all(x in f for x in want["banned"]): break
time.sleep(2); f = sh("iptables -S").stdout; got = sorted(re.findall(r"-s (127\.0\.0\.\d+)/32", f))
check("those who guess are banned, and nobody else", got == want["banned"], (got, f, open("/tmp/f2b.log").read()[-700:])); check("for what goes to the containers", "-A DOCKER-USER" in f, f); s.terminate(); s.wait(20)

# ---- logrotate ----
log = open("/tmp/killed", "w"); log.close(); open("/usr/local/bin/docker", "w").write("#!/bin/sh\necho \"$@\" >> /tmp/killed\n"); os.chmod("/usr/local/bin/docker", 0o755); size = os.path.getsize(D + "/access.log")
r = sh("logrotate -f /etc/logrotate.conf"); check("logrotate renames the log and makes none", r.returncode == 0 and sorted(os.listdir(D)) == ["access.log.1"] and os.path.getsize(D + "/access.log.1") == size, (r.stderr, os.listdir(D)))
check("and sends the signal once", open("/tmp/killed").read() == "kill -s HUP rattle-tlsweb-1-1 rattle-tlsweb-2-1\n", open("/tmp/killed").read())
for k in range(16): open(D + "/access.log", "w").write("line %d\n" % k); sh("logrotate -f /etc/logrotate.conf")
a = sorted(os.listdir(D)); check("fourteen are kept, all but the last compressed", len(a) == 14 and "access.log.1" in a and "access.log.14.gz" in a, a); sys.exit(fail)
