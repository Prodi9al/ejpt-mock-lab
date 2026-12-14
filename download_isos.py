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

for name in ("virtio-win.iso", "win2022-eval.iso"):
    dst = base / name
    tmp = base / f"{name}.part"
    if tmp.exists():
        tmp.unlink()
    subprocess.run(
        ["curl", "-fL", "--retry", "5", "--retry-delay", "5", "-o", str(tmp), urls[name]],
        check=True,
    )
    size = tmp.stat().st_size
    want = expected.get(name)
    if want is not None and size != want:
        raise SystemExit(f"{name}: size {size} != expected {want}; leaving {tmp}")
    os.replace(tmp, dst)
    os.chown(dst, 0, kvm_gid)
    os.chmod(dst, 0o440)
    print(f"{name}: download complete ({size} bytes)")
