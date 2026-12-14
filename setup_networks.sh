#!/usr/bin/env bash
set -euo pipefail

# Create Docker networks if they don't exist
docker network create ejpt_dmz >/dev/null 2>&1 || true
docker network create ejpt_internal >/dev/null 2>&1 || true

# Create libvirt network if it doesn't exist
if ! virsh net-info ejpt-internal >/dev/null 2>&1; then
    virsh net-define /dev/stdin <<EOF
<network>
  <name>ejpt-internal</name>
  <forward mode='bridge'/>
  <bridge name='br-ejpt-int'/>
  <ip address='10.10.20.1'>
    <dhcp>
      <range start='10.10.20.100' end='10.10.20.200'/>
    </dhcp>
  </ip>
</network>
EOF
    virsh net-start ejpt-internal || true
fi

# Ensure networks are active
virsh net-start ejpt-internal 2>/dev/null || true

echo "Networks configured successfully"
