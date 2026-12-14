# eJPT Mock Lab

A self-hosted, reseedable mock eJPT environment: DMZ web app, internal Linux host,
Windows Server 2022 target, grading daemon, and a Discord bot for lab control and
answer submission.

## Layout

| Path | Purpose |
| --- | --- |
| `compose/` | Docker Compose stack: `dmz-web` (10.10.10.10) and `int-linux` (10.10.20.20) |
| `libvirt/` | Windows Server 2022 base-image build and overlay provisioning scripts |
| `ejpt-lab.sh` | Orchestrator: `start`, `stop`, `status`, `revert`, `reset` |
| `ejpt-labd.py` | Control daemon over a Unix socket: lab actions, grading, join helper |
| `verify_lab.py` | End-to-end verification of containers, Windows guest, flags and isolation |
| `apply-firewall.sh` | Host firewall rules enforcing lab network isolation |
| `setup_networks.sh` | Idempotent creation of the Docker and libvirt networks |
| `setup_storage.sh` | Idempotent provisioning of the LVM volume and libvirt bind mount |
| `bot/` | Discord bot for `/ejpt`, `/ejpt-questions`, `/ejpt-join`, `/ejpt-grade` |
| `systemd/` | systemd units for the control daemon and the Discord bot |
| `docs/` | Student handout and instructor solve path |

Runtime state, secrets, and guest images are intentionally excluded from this repo.

## Storage layout

The Windows guest images and ISOs are large, so they live on a dedicated LVM
logical volume rather than on the root filesystem:

```
/dev/ubuntu-vg/ejpt-lab-lv  →  /opt/ejpt-lab/data          (ext4, LV mount)
  /opt/ejpt-lab/data/libvirt/ejpt  →  /var/lib/libvirt/ejpt  (bind mount)
    ├── isos/    win2022-eval.iso, virtio-win.iso
    └── images/  win2022-base.qcow2, win2022-overlay.qcow2
```

`/opt/ejpt-lab/data` is a mount point. Never delete it with `rm -rf`: the
recursive delete follows into the mounted volume and destroys the guest images
and ISOs. To redeploy the application tree, replace its contents in place
instead, and run `setup_storage.sh` afterwards to repair the bind mount.

`setup_storage.sh` is idempotent and recreates both the LV mount and the bind
mount if either is missing.

## Architecture

```
                       tailscale0
                           |
                    host (firewall)
                           |
            +--------------+--------------+
            |                             |
     br-ejpt-dmz 10.10.10.0/24    br-ejpt-int 10.10.20.0/24
            |                             |
      dmz-web 10.10.10.10         int-linux 10.10.20.20
                                       |
                                  int-win 10.10.20.30
                              (Windows Server 2022)
```

- `dmz-web` bridges the DMZ and internal networks and is the pivot point.
- `10.10.20.0/24` is not advertised over Tailscale; it is reachable only through the pivot.
- The internal bridge drops traffic to LAN, Tailscale, and the host.

## Requirements

- Ubuntu/Debian host with Docker, Docker Compose, libvirt, qemu, KVM
- Tailscale with the `10.10.10.0/24` route approved
- Windows Server 2022 ISO (checksums in `libvirt/iso_checksums.sha256`)
- Root access for firewall rules, systemd units, and `/opt/ejpt-lab/secrets`

## Deploy

```bash
sudo mkdir -p /opt/ejpt-lab
sudo cp -r compose libvirt ejpt-lab.sh ejpt-labd.py verify_lab.py apply-firewall.sh /opt/ejpt-lab/
sudo mkdir -p /opt/ejpt-lab/secrets
sudo chmod 700 /opt/ejpt-lab/secrets
```

Provision storage (LVM volume + libvirt bind mount) and networks:

```bash
sudo /opt/ejpt-lab/setup_storage.sh
sudo /opt/ejpt-lab/setup_networks.sh
```

Generate the seeded secrets and per-target environment files:

```bash
sudo /opt/ejpt-lab/secrets/generate_seed.py
```

Bring up the lab:

```bash
sudo /opt/ejpt-lab/ejpt-lab.sh start
sudo /opt/ejpt-lab/verify_lab.py
```

Build the Windows target (first run only, needs the ISOs):

```bash
sudo /opt/ejpt-lab/download_isos.py
sudo /opt/ejpt-lab/libvirt/build_win_base.sh
sudo /opt/ejpt-lab/libvirt/build_win_overlay.sh
```

`download_isos.py` reads the two source URLs from
`/opt/ejpt-lab/secrets/iso_urls.json` and verifies each download against the
published sizes and the SHA-256 sums recorded in
`libvirt/iso_checksums.sha256`.

## Secrets layout (`/opt/ejpt-lab/secrets`, root-only)

| File | Contents |
| --- | --- |
| `answer_key.json` | Seeded flags, credentials, and expected answers |
| `dmz-web.env`, `int-linux.env` | Per-container environment including `WEB_SESSION_SECRET` |
| `win-base.env`, `int-win.env` | Windows build and overlay credentials |
| `generate_seed.py` | Generates a fresh seed and all derived files |
| `tailscale_authkey` | Optional reusable Tailscale auth key used by `/ejpt-join` |

## Discord bot

Copy `bot/ejpt_bot.py` to `/opt/ejpt-lab/bot/`, create a virtualenv with
`bot/requirements.txt`, then install `systemd/ejpt-bot.service` and provide
`/opt/ejpt-lab/secrets/bot.env` from `.env.example`:

```bash
sudo systemctl enable --now ejpt-bot.service
```

The bot talks to `ejpt-labd.py` over `/run/ejpt-lab/control.sock`; no lab
credentials are exposed to the bot process.

## Documentation

- `docs/STUDENT-HANDOUT.md` — candidate briefing
- `docs/SOLVE-PATH.md` — instructor walkthrough (no seeded values)
- `docs/TESTER-README.md` — readme shipped in the tester pack
- `ejpt_mock_questions.md` — the 45-question assessment sheet

Build the tester pack (the four tester documents, leak-scanned, nothing else):

```bash
./build_tester_pack.sh
```

## Disclaimer

This is a training environment. The targets, credentials, and flags are local and
seeded per run; nothing here targets a third-party system.
