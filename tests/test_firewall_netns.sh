#!/bin/bash
# 2.1.2 (PRE-13 L6): ferm.conf, rendered and loaded in a private network namespace, decides who can reach
# what. Two namespaces joined by a veth pair: "prestium" (the rules) and "net" (stand-in Internet at
# 203.0.113.1 and 240.0.0.1, LAN at 10.99.0.1). Probes run as each uid (setpriv, no supplementary
# groups unless given) and check:
#   * the per-uid matrix: user, prestium-localweb, i2pd, Tor, The Lounge (both), DoH, clock, root, others,
#     on loopback ports and to the network;
#   * H1: uid 1000 with group prestium-localweb (what "sg prestium-localweb" gave) reaches none of the
#     local pages (7070 7071 7685 9000 9010); only the uid prestium-localweb does (7071 7685 9000 9010);
#   * PRE-15: only the console filter's uid (prestium-i2pconsole) reaches the i2pd console (7070), and
#     nothing else: not the network, not the other local pages; the local-only Firefox gets the filter;
#   * M1: with i2pd's port open inbound, only the i2pd uid can answer on it (a user process bound to the
#     port gets nothing out, TCP or UDP), and with the port file gone (i2pd stopped) nothing comes in;
#   * L4: i2pd can't reach private (10.99.0.1) or reserved (240.0.0.1) addresses, Tor can't reach
#     reserved ones but keeps the LAN (bridges);
#   * IPv6: nothing leaves, not even to ::1.
# How: ferm --noexec renders the ruleset (named users replaced by numbers), iptables-restore-translate
# turns it into nftables (meta skuid/skgid, ct state), which is loaded with nft. This kernel-independent
# route is needed because many kernels (CI containers, this repository's build box) have no xt_owner for
# legacy iptables. Limits, by construction: nft's "meta skuid != N" does not match packets without a
# socket (kernel resets), where xt_owner's "! --uid-owner" does, so the M1 rule's effect on those is not
# covered here; the Snowflake include is empty; the early drop-all (L1) is checked only if legacy
# iptables with the owner match works here (else SKIP).
# Needs root (or sudo -n), ip netns, nft, ferm, iptables-restore-translate, setpriv and python3; SKIPs
# (exit 0, nothing claimed) when any is missing or the namespaces can't be set up.
set -u
R=$(cd "$(dirname "$0")/.." && pwd); I=$R/config/includes.chroot
PATH=$PATH:/usr/sbin:/sbin
skip(){ echo "SKIP $*"; exit 0; }
if [ "$(id -u)" != 0 ]; then
  sudo -n true 2>/dev/null || skip "firewall netns test: needs root or sudo -n"
  exec sudo -n env PATH="$PATH" PRESTIUM_NETNS_TEST=1 bash "$0" "$@"
fi
for c in ip nft ferm iptables-restore-translate ip6tables-restore-translate setpriv python3; do
  command -v $c >/dev/null || skip "firewall netns test: $c missing"
done
fail=0; ok(){ echo "OK   $*"; }; bad(){ echo "FAIL $*"; fail=1; }
W=$(mktemp -d); A=prestium-fw-$$; B=net-fw-$$; C=early-fw-$$
cleanup(){ for n in $A $B $C; do ip netns pids $n 2>/dev/null | xargs -r kill 2>/dev/null; ip netns del $n 2>/dev/null; done; rm -rf "$W"; }
trap cleanup EXIT
chmod 755 "$W"
# uids (numbers in the rendered rules)
U_USER=1000; U_I2PD=2000; U_TOR=2101; U_LOUNGE=2102; U_LOUNGE_TOR=2103; U_PTDNS=2104; U_HTP=2105; U_LW=2201; U_CP=2202; U_OTHER=2999
render(){ # PORT-or-none OUT
  : > "$W/pt.conf"
  sed -e "s#\`/usr/local/lib/prestium/i2pd-port-get\`#\`echo $1\`#" -e "s#'/etc/ferm/prestium-tor-pt.conf'#'$W/pt.conf'#" \
      -e "s/= debian-tor;/= $U_TOR;/;s/= prestium-localweb;/= $U_LW;/;s/= prestium-i2pconsole;/= $U_CP;/;s/= thelounge;/= $U_LOUNGE;/;s/= thelounge-tor;/= $U_LOUNGE_TOR;/" \
      -e "s/= prestium-ptdns;/= $U_PTDNS;/;s/uid-owner prestium-htp/uid-owner $U_HTP/" "$I/etc/ferm/ferm.conf" > "$W/ferm.conf"
  ferm --noexec --lines "$W/ferm.conf" 2>"$W/ferm.err" | grep -v '^#' > "$W/rules.txt" || return 1
  # ferm prints the IPv4 tables first (filter, nat), then IPv6: split at the third *filter/*nat header
  awk -v o4="$W/r4" -v o6="$W/r6" '/^\*/{n++} {print > (n<=2 ? o4 : o6)}' "$W/rules.txt"
  { echo "flush ruleset"; iptables-restore-translate -f "$W/r4" && ip6tables-restore-translate -f "$W/r6"; } > "$2" 2>"$W/tr.err"
}
render 23456 "$W/open.nft" || skip "firewall netns test: ferm/iptables-restore-translate could not render ferm.conf ($(head -c 200 "$W/ferm.err" "$W/tr.err" 2>/dev/null | tr '\n' ' '))"
render none "$W/closed.nft" || skip "firewall netns test: render without a port failed"
grep -q 'skuid != 2000' "$W/open.nft" && ! grep -q 'sport 23456' "$W/closed.nft" && ok "rendered: M1 drop for port 23456, and none without a port" || bad "M1 rule in the rendered rules"
grep -q 'skuid 2201' "$W/open.nft" && ! grep -q 'skgid' "$W/open.nft" && ok "rendered: the local pages' rule is by uid (no gid rule)" || bad "localweb rule is not by uid"
# the lab
ip netns add $A 2>/dev/null && ip netns add $B 2>/dev/null || skip "firewall netns test: cannot create network namespaces"
ip link add fwa$$ type veth peer name fwb$$ 2>/dev/null || skip "firewall netns test: no veth"
ip link set fwa$$ netns $A; ip link set fwb$$ netns $B
ip -n $A addr add 10.99.0.2/24 dev fwa$$; ip -n $B addr add 10.99.0.1/24 dev fwb$$
ip -n $B addr add 203.0.113.1/32 dev fwb$$; ip -n $B addr add 240.0.0.1/32 dev fwb$$ 2>/dev/null
for n in $A $B; do ip -n $n link set lo up; done
ip -n $A link set fwa$$ up; ip -n $B link set fwb$$ up; ip -n $A route add default via 10.99.0.1
ip netns exec $A nft -f - <<<"flush ruleset" 2>/dev/null || skip "firewall netns test: nftables not usable in a namespace"
cat > "$W/probe.py" <<'PY'
import errno, socket, sys
# probe.py tcp|tcp6 HOST PORT  |  in HOST PORT (TCP: read the banner)  |  inudp HOST PORT (UDP: wait for the reply)
m, h, p = sys.argv[1], sys.argv[2], int(sys.argv[3])
try:
    if m in ("tcp", "tcp6"):
        s = socket.socket(socket.AF_INET6 if m == "tcp6" else socket.AF_INET); s.settimeout(2); s.connect((h, p)); print("CONNECTED")
    elif m == "in":
        s = socket.create_connection((h, p), timeout=3); print("BANNER" if s.recv(64) else "EMPTY")
    else:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.settimeout(3); s.sendto(b"x", (h, p)); s.recvfrom(64); print("REPLY")
except socket.timeout: print("TIMEOUT")
except OSError as e: print(errno.errorcode.get(e.errno, str(e.errno)))
PY
cat > "$W/listen.py" <<'PY'
import selectors, socket, sys
# listen.py FAMILY ADDR PORT...: accept and close (TCP); "serve" ADDR PORT: banner on TCP, echo on UDP
sel = selectors.DefaultSelector()
fam = socket.AF_INET6 if sys.argv[1] == "6" else socket.AF_INET
serve = sys.argv[1] == "serve"
ports = sys.argv[3:]
for p in ports:
    t = socket.socket(fam); t.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1); t.bind((sys.argv[2], int(p))); t.listen(64)
    sel.register(t, selectors.EVENT_READ, "t")
    if serve:
        u = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); u.bind((sys.argv[2], int(p))); sel.register(u, selectors.EVENT_READ, "u")
print("ready", flush=True)
while True:
    for k, _ in sel.select():
        if k.data == "t":
            c, _a = k.fileobj.accept()
            if serve:
                try: c.sendall(b"hello\n")
                except OSError: pass
            c.close()
        else:
            d, a = k.fileobj.recvfrom(64); k.fileobj.sendto(b"reply", a)
PY
chmod 644 "$W/probe.py" "$W/listen.py"
LO_PORTS="4444 4447 4450 4500 6668 7070 7071 7685 9000 9010 9050 9051 17600 40000"
start_listener(){ # ns uid args... ; waits for "ready"
  local ns=$1 u=$2; shift 2
  ip netns exec $ns setpriv --reuid $u --regid $u --clear-groups python3 "$W/listen.py" "$@" > "$W/l.$ns.$u.$$" 2>&1 &
  for _ in $(seq 50); do grep -q ready "$W/l.$ns.$u.$$" 2>/dev/null && return 0; sleep 0.1; done; return 1
}
start_listener $A 0 4 127.0.0.1 $LO_PORTS || skip "firewall netns test: loopback listeners did not start"
start_listener $B 0 4 0.0.0.0 443 || skip "firewall netns test: outside listener did not start"
V6=0; start_listener $A 0 6 ::1 9050 2>/dev/null && V6=1
pr(){ # uid gid groups(""=none) proto host port
  local gs=--clear-groups; [ -n "$3" ] && gs="--groups $3"
  ip netns exec $A setpriv --reuid $1 --regid $2 $gs python3 "$W/probe.py" "$4" "$5" "$6" 2>&1; }
# sanity, without rules: every target answers (else the lab is broken and nothing below would mean anything)
for t in "127.0.0.1 9050" "203.0.113.1 443" "10.99.0.1 443" "240.0.0.1 443"; do
  set -- $t; [ "$(pr 1000 1000 '' tcp $1 $2)" = CONNECTED ] || skip "firewall netns test: lab target $1:$2 unreachable without rules"
done
ip netns exec $A nft -f "$W/open.nft" 2>"$W/nft.err" || skip "firewall netns test: nft could not load the translated rules ($(head -c 200 "$W/nft.err"))"
ok "translated ferm.conf loaded in the namespace"
exp(){ # label uid gid groups proto host port want(C|B)
  local r; r=$(pr "$2" "$3" "$4" "$5" "$6" "$7")
  case "$r" in CONNECTED|ECONNREFUSED|TIMEOUT|EPERM|EACCES|EHOSTUNREACH|ENETUNREACH) ;; *) bad "$1 -> $6:$7: probe did not run ($r)"; return ;; esac
  if [ "$8" = C ]; then [ "$r" = CONNECTED ] && ok "$1 -> $6:$7 connects" || bad "$1 -> $6:$7: $r (should connect)"
  else [ "$r" != CONNECTED ] && ok "$1 -> $6:$7 blocked ($r)" || bad "$1 -> $6:$7 CONNECTED (should be blocked)"; fi
}
row(){ # label uid gid groups "C-ports" (others in LO_PORTS blocked) "net-targets C" "net-targets B"
  local l=$1 u=$2 g=$3 gs=$4 cp=" $5 " p t
  for p in $LO_PORTS; do case "$cp" in *" $p "*) exp "$l" $u $g "$gs" tcp 127.0.0.1 $p C ;; *) exp "$l" $u $g "$gs" tcp 127.0.0.1 $p B ;; esac; done
  for t in $6; do exp "$l" $u $g "$gs" tcp ${t%:*} ${t#*:} C; done
  for t in $7; do exp "$l" $u $g "$gs" tcp ${t%:*} ${t#*:} B; done
}
NET="203.0.113.1:443"; LAN="10.99.0.1:443"; RES="240.0.0.1:443"
row "user" $U_USER $U_USER "" "4444 4447 4450 9050 17600" "" "$NET $LAN $RES"
row "user+group localweb (sg)" $U_USER $U_LW "$U_LW" "4444 4447 4450 9050 17600" "" "$NET $LAN"
row "prestium-localweb" $U_LW $U_LW "" "7071 7685 9000 9010" "" "$NET $LAN"
# 2.1.2 (PRE-15): the console only through its filter; only the filter's uid reaches the console itself
row "prestium-i2pconsole (console filter)" $U_CP $U_CP "" "7070" "" "$NET $LAN"
row "user+group i2pconsole" $U_USER $U_CP "$U_CP" "4444 4447 4450 9050 17600" "" "$NET $LAN"
row "i2pd" $U_I2PD $U_I2PD "" "4500" "$NET" "$LAN $RES"
row "tor" $U_TOR $U_TOR "" "17600 40000" "$NET $LAN" "$RES"
row "thelounge" $U_LOUNGE $U_LOUNGE "" "6668" "" "$NET"
row "thelounge-tor" $U_LOUNGE_TOR $U_LOUNGE_TOR "" "9050" "" "$NET"
row "prestium-ptdns" $U_PTDNS $U_PTDNS "" "4444" "" "$NET"
row "prestium-htp" $U_HTP $U_HTP "" "9050" "" "$NET"
row "root" 0 0 "" "" "" "$NET $LAN"
row "other system uid" $U_OTHER $U_OTHER "" "" "" "$NET"
if [ $V6 = 1 ]; then exp "user (IPv6)" $U_USER $U_USER "" tcp6 ::1 9050 B; exp "root (IPv6)" 0 0 "" tcp6 ::1 9050 B
else echo "SKIP IPv6 probes (no ::1 in the namespace)"; fi
# M1: i2pd's port 23456 open inbound; who may answer on it
inb(){ # label uid ruleset want-tcp want-udp
  ip netns exec $A nft -f "$3"
  start_listener $A $2 serve 0.0.0.0 23456 || { bad "$1: listener as uid $2 did not start"; return; }
  local t u; t=$(ip netns exec $B python3 "$W/probe.py" in 10.99.0.2 23456); u=$(ip netns exec $B python3 "$W/probe.py" inudp 10.99.0.2 23456)
  [ "$t" = "$4" ] && ok "$1: TCP from outside $t" || bad "$1: TCP from outside $t (want $4)"
  [ "$u" = "$5" ] && ok "$1: UDP from outside $u" || bad "$1: UDP from outside $u (want $5)"
  pkill -f "listen.py serve 0.0.0.0 23456" 2>/dev/null; sleep 0.3
}
inb "i2pd on its port" $U_I2PD "$W/open.nft" BANNER REPLY
inb "a user process on i2pd's port (stale rule)" $U_USER "$W/open.nft" TIMEOUT TIMEOUT
inb "i2pd stopped (port file gone, ferm reloaded)" $U_I2PD "$W/closed.nft" TIMEOUT TIMEOUT
inb "a user process after i2pd stopped" $U_USER "$W/closed.nft" TIMEOUT TIMEOUT
# L1: the early drop-all, if legacy iptables has the owner match here
if command -v iptables-legacy >/dev/null && ip netns add $C 2>/dev/null; then
  ip -n $C link set lo up
  ip netns exec $C sh "$I/usr/local/sbin/prestium-firewall-early" >/dev/null 2>&1; erc=$?
  if ip netns exec $C iptables-legacy -S OUTPUT 2>/dev/null | grep -qx -- '-A OUTPUT -o lo -m owner --uid-owner 0 -j ACCEPT'; then
    ip netns exec $C setpriv --reuid 0 --regid 0 --clear-groups python3 "$W/listen.py" 4 127.0.0.1 7070 > "$W/l.early" 2>&1 &
    sleep 0.5
    r=$(ip netns exec $C setpriv --reuid 1000 --regid 1000 --clear-groups python3 "$W/probe.py" tcp 127.0.0.1 7070)
    [ "$r" != CONNECTED ] && ok "early drop-all: user can't reach 127.0.0.1:7070 ($r)" || bad "early drop-all: user reaches 7070"
    r=$(ip netns exec $C python3 "$W/probe.py" tcp 127.0.0.1 7070)
    [ "$r" = CONNECTED ] && [ $erc = 0 ] && ok "early drop-all: root still reaches loopback, exit 0" || bad "early drop-all: root $r, exit $erc"
  else
    echo "SKIP early drop-all probes (no owner match for legacy iptables in this kernel; tests/test_firewall_early.sh checks the script)"
  fi
else echo "SKIP early drop-all probes (no iptables-legacy or namespace)"; fi
[ $fail = 0 ] && echo "firewall netns: OK"; exit $fail
