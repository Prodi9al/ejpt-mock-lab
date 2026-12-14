#!/usr/bin/env bash
set -euo pipefail

iptables -N DOCKER-USER 2>/dev/null || true
ip6tables -N DOCKER-USER 2>/dev/null || true

clear_ejpt() {
  local cmd="$1" chain="$2" rule
  while "$cmd" -S "$chain" | grep -q "EJPT-ISO"; do
    rule="$("$cmd" -S "$chain" | grep "EJPT-ISO" | head -n1 | sed 's/^-A /-D /')"
    "$cmd" $rule
  done
}
for chain in INPUT DOCKER-USER; do
  clear_ejpt iptables "$chain"
  clear_ejpt ip6tables "$chain"
done

# Docker adds its own raw PREROUTING drop for static container IPs when
# containers start. Accept tailnet -> DMZ before that rule is evaluated.
while iptables -t raw -S PREROUTING 2>/dev/null | grep -q "EJPT-ISO"; do
  rule="$(iptables -t raw -S PREROUTING | grep "EJPT-ISO" | head -n1 | sed 's/^-A /-D /')"
  iptables -t raw $rule
done
iptables -t raw -I PREROUTING 1 -i tailscale0 -d 10.10.10.0/24 -m comment --comment "EJPT-ISO" -j ACCEPT

# Host INPUT: lab bridges may only receive replies; all new host-bound traffic is dropped.
iptables -I INPUT 1 -i br-ejpt-int -m comment --comment "EJPT-ISO" -j DROP
iptables -I INPUT 1 -i br-ejpt-dmz -m comment --comment "EJPT-ISO" -j DROP
iptables -I INPUT 1 -i br-ejpt-int -m conntrack --ctstate ESTABLISHED,RELATED -m comment --comment "EJPT-ISO" -j ACCEPT
iptables -I INPUT 1 -i br-ejpt-dmz -m conntrack --ctstate ESTABLISHED,RELATED -m comment --comment "EJPT-ISO" -j ACCEPT

ip6tables -I INPUT 1 -i br-ejpt-int -m comment --comment "EJPT-ISO" -j DROP
ip6tables -I INPUT 1 -i br-ejpt-dmz -m comment --comment "EJPT-ISO" -j DROP

# DOCKER-USER (FORWARD): first match wins.
# 1. Return traffic for existing flows (internet replies to dmz-web, etc.).
iptables -A DOCKER-USER -m conntrack --ctstate ESTABLISHED,RELATED -m comment --comment "EJPT-ISO" -j ACCEPT
# 2. The only inbound path to the lab: a Tailscale peer to the DMZ subnet.
iptables -A DOCKER-USER -i tailscale0 -o br-ejpt-dmz -d 10.10.10.0/24 -m comment --comment "EJPT-ISO" -j ACCEPT
# 3. Reverse-shell allowance: dmz-web -> any tailnet peer on a narrow TCP listener range (team listeners).
#    The team must deliberately pick a port inside 40000-40999.
iptables -A DOCKER-USER -i br-ejpt-dmz -o tailscale0 -s 10.10.10.10/32 -d 100.64.0.0/10 -p tcp --dport 40000:40999 -m comment --comment "EJPT-ISO" -j ACCEPT
# 3b. Standard pivot-tool callback port (chisel and similar agents default to 1080).
iptables -A DOCKER-USER -i br-ejpt-dmz -o tailscale0 -s 10.10.10.10/32 -d 100.64.0.0/10 -p tcp --dport 1080 -m comment --comment "EJPT-ISO" -j ACCEPT
# 4. DMZ must not initiate to tailnet, LAN, other Docker bridges, or the internal subnet.
iptables -A DOCKER-USER -i br-ejpt-dmz -d 100.64.0.0/10 -m comment --comment "EJPT-ISO" -j DROP
iptables -A DOCKER-USER -i br-ejpt-dmz -d 192.168.0.0/16 -m comment --comment "EJPT-ISO" -j DROP
iptables -A DOCKER-USER -i br-ejpt-dmz -d 172.16.0.0/12 -m comment --comment "EJPT-ISO" -j DROP
iptables -A DOCKER-USER -i br-ejpt-dmz -d 10.10.20.0/24 -m comment --comment "EJPT-ISO" -j DROP
# 5. The internal bridge is not a router. Same-bridge traffic is switched and never reaches here.
iptables -A DOCKER-USER -i br-ejpt-int ! -o br-ejpt-int -m comment --comment "EJPT-ISO" -j DROP
# 6. No forwarded packet from any other interface (host LAN, Wi-Fi, other Docker nets, tailscale0
#    without rule 2) may enter either lab subnet. Tailscale is the only accepted source above.
iptables -A DOCKER-USER -d 10.10.10.0/24 -m comment --comment "EJPT-ISO" -j DROP
iptables -A DOCKER-USER -d 10.10.20.0/24 -m comment --comment "EJPT-ISO" -j DROP

# IPv6 has no lab use; drop anything entering or leaving the lab bridges.
ip6tables -A DOCKER-USER -i br-ejpt-dmz -m comment --comment "EJPT-ISO" -j DROP
ip6tables -A DOCKER-USER -i br-ejpt-int -m comment --comment "EJPT-ISO" -j DROP
ip6tables -A DOCKER-USER -o br-ejpt-dmz -m comment --comment "EJPT-ISO" -j DROP
ip6tables -A DOCKER-USER -o br-ejpt-int -m comment --comment "EJPT-ISO" -j DROP
