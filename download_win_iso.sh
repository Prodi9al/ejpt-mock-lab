#!/usr/bin/env bash
set -euo pipefail

url='https://go.microsoft.com/fwlink/p/?LinkID=2195280&clcid=0x409&culture=en-us&country=US'
iso_dir='/var/lib/libvirt/ejpt/isos'
dst="${iso_dir}/win2022-eval.iso"
tmp="${iso_dir}/win2022-eval.iso.part"
expected=5044094976

# Never resume into the final path: concurrent writers corrupt the image.
rm -f "$tmp"
curl -fL --retry 5 --retry-delay 5 -o "$tmp" "$url"

size="$(stat -c %s "$tmp")"
if [ "$size" -ne "$expected" ]; then
  echo "error: downloaded ${size} bytes, expected ${expected}; file left at ${tmp}" >&2
  exit 1
fi
mv -f "$tmp" "$dst"
chown root:kvm "$dst"
chmod 0440 "$dst"
sha256sum "$dst" | tee "${iso_dir}/win2022-eval.iso.sha256"
chmod 0644 "${iso_dir}/win2022-eval.iso.sha256"
