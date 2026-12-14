#!/usr/bin/env python3
import grp
import json
import os
import subprocess
from pathlib import Path

urls = json.loads(Path("/opt/ejpt-lab/secrets/iso_urls.json").read_text())
base = Path("/var/lib/libvirt/ejpt/isos")
expected = {"win2022-eval.iso": 5044094976, "virtio-win.iso": None}
kvm_gid = grp.getgrnam("kvm").gr_gid

base.mkdir(parents=True, exist_ok=True)

for name in ("virtio-win.iso", "win2022-eval.iso"):
    dst = base / name
    tmp = base / f"{name}.part"
    want = expected.get(name)

    # Already complete: keep it and skip the download.
    if dst.exists() and (want is None or dst.stat().st_size == want):
        print(f"{name}: already present ({dst.stat().st_size} bytes)")
        continue

    # Resume a partial download instead of starting over.
    resume = tmp.exists()
    cmd = ["curl", "-fL", "--retry", "5", "--retry-delay", "5", "-C", "-",
           "-o", str(tmp), urls[name]]
    print(f"{name}: downloading ({'resuming' if resume else 'starting'}): {urls[name]}")
    subprocess.run(cmd, check=True)

    size = tmp.stat().st_size
    if want is not None and size != want:
        raise SystemExit(f"{name}: size {size} != expected {want}; leaving {tmp}")
    os.replace(tmp, dst)
    os.chown(dst, 0, kvm_gid)
    os.chmod(dst, 0o440)
    print(f"{name}: download complete ({size} bytes)")
