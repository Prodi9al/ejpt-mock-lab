import asyncio
import json
import os
import socket
import time
from pathlib import Path
from typing import Literal

import discord
from discord import app_commands


DISCORD_TOKEN = os.environ["DISCORD_TOKEN"]
GUILD_ID = int(os.environ["DISCORD_GUILD_ID"])
EJPT_CHANNEL_ID = int(os.environ["EJPT_CHANNEL_ID"])
EJPT_ALLOWED_ROLES = {
    int(role_id)
    for role_id in os.environ.get("EJPT_ALLOWED_ROLES", "").split(",")
    if role_id.strip()
}
EJPT_SOCK_PATH = os.environ.get("EJPT_SOCK_PATH", "/run/ejpt-lab/control.sock")
QUESTIONS_PATH = Path(
    os.environ.get("EJPT_QUESTIONS_PATH", "/var/lib/ejpt-lab/ejpt_mock_questions.md")
)

intents = discord.Intents.none()
intents.guilds = True
client = discord.Client(intents=intents)
tree = app_commands.CommandTree(client)
guild = discord.Object(id=GUILD_ID)
ejpt_lock = asyncio.Lock()
last_reset = 0.0
last_grade_by_user: dict[int, float] = {}


def send_ejpt_request(payload: dict | str) -> dict:
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        sock.settimeout(125)
        sock.connect(EJPT_SOCK_PATH)
        sock.sendall(payload.encode("utf-8") if isinstance(payload, str) else json.dumps(payload).encode("utf-8"))
        sock.shutdown(socket.SHUT_WR)
        chunks: list[bytes] = []
        while True:
            data = sock.recv(4096)
            if not data:
                break
            chunks.append(data)
    return json.loads(b"".join(chunks).decode("utf-8"))


async def require_ejpt_access(interaction: discord.Interaction) -> discord.Member | None:
    if interaction.channel_id != EJPT_CHANNEL_ID:
        await interaction.response.send_message(
            f"Run this command in <#{EJPT_CHANNEL_ID}>.", ephemeral=True
        )
        return None
    member = interaction.user
    if not isinstance(member, discord.Member) or not any(
        role.id in EJPT_ALLOWED_ROLES for role in member.roles
    ):
        await interaction.response.send_message(
            "You need an eJPT lab role to use this command.", ephemeral=True
        )
        return None
    return member


@tree.command(
    name="ejpt",
    description="Control the eJPT mock lab (start, stop, reset, revert, status).",
    guild=guild,
)
@app_commands.describe(action="Lab action to run.")
async def ejpt_control(
    interaction: discord.Interaction,
    action: Literal["status", "start", "stop", "revert", "reset"],
) -> None:
    global last_reset

    member = await require_ejpt_access(interaction)
    if member is None:
        return

    if action in ("reset", "revert"):
        elapsed = time.monotonic() - last_reset
        if elapsed < 120:
            wait_s = int(120 - elapsed)
            await interaction.response.send_message(
                f"Reset is on cooldown. Try again in {wait_s}s.", ephemeral=True
            )
            return

    await interaction.response.defer(ephemeral=(action == "status"), thinking=True)
    async with ejpt_lock:
        try:
            resp = await asyncio.to_thread(send_ejpt_request, action)
        except (OSError, json.JSONDecodeError, TimeoutError):
            await interaction.followup.send(
                "eJPT lab controller is currently unreachable. Ask a server lead.",
                ephemeral=True,
            )
            return
        if action in ("reset", "revert") and resp.get("ok"):
            last_reset = time.monotonic()

    output = str(resp.get("output") or "Done.")
    prefix = f"**eJPT Lab (`{action}`)** — requested by {member.mention}\n" if action != "status" else ""
    await interaction.followup.send(
        f"{prefix}```\n{output[:1700]}\n```", ephemeral=(action == "status")
    )


@tree.command(
    name="ejpt-questions",
    description="Download the 45-question eJPT mock assessment sheet.",
    guild=guild,
)
async def ejpt_questions(interaction: discord.Interaction) -> None:
    member = await require_ejpt_access(interaction)
    if member is None:
        return
    if not QUESTIONS_PATH.exists():
        await interaction.response.send_message(
            "Question sheet not generated yet.", ephemeral=True
        )
        return
    await interaction.response.send_message(
        "Here is the 45-question eJPT mock sheet. Submit your answers with `/ejpt-grade`.",
        file=discord.File(QUESTIONS_PATH, filename=QUESTIONS_PATH.name),
        ephemeral=True,
    )


@tree.command(
    name="ejpt-join",
    description="Get Tailscale onboarding and lab entry instructions.",
    guild=guild,
)
async def ejpt_join(interaction: discord.Interaction) -> None:
    member = await require_ejpt_access(interaction)
    if member is None:
        return
    await interaction.response.defer(ephemeral=True, thinking=True)
    try:
        resp = await asyncio.to_thread(
            send_ejpt_request, {"cmd": "join", "user_id": member.id}
        )
    except (OSError, json.JSONDecodeError, TimeoutError):
        await interaction.followup.send(
            "eJPT lab controller is currently unreachable. Ask a server lead.",
            ephemeral=True,
        )
        return
    await interaction.followup.send(
        f"```\n{str(resp.get('output', 'Error'))[:1800]}\n```", ephemeral=True
    )


@tree.command(
    name="ejpt-grade",
    description="Submit your 45 eJPT mock answers (.md/.txt file) for grading.",
    guild=guild,
)
@app_commands.describe(answers_file="Text/Markdown file with lines like '1: answer' or 'Q1: answer'.")
async def ejpt_grade(
    interaction: discord.Interaction, answers_file: discord.Attachment
) -> None:
    member = await require_ejpt_access(interaction)
    if member is None:
        return

    now = time.monotonic()
    if now - last_grade_by_user.get(member.id, 0) < 900:
        wait_m = max(1, int((900 - (now - last_grade_by_user[member.id])) // 60))
        await interaction.response.send_message(
            f"Grading is on a 15-minute cooldown. Try again in ~{wait_m}m.", ephemeral=True
        )
        return
    if answers_file.size > 65536:
        await interaction.response.send_message(
            "File too large (max 64 KB).", ephemeral=True
        )
        return

    await interaction.response.defer(ephemeral=True, thinking=True)
    text = (await answers_file.read()).decode("utf-8", errors="replace")
    try:
        resp = await asyncio.to_thread(
            send_ejpt_request, {"cmd": "grade", "user_id": member.id, "answers": text}
        )
    except (OSError, json.JSONDecodeError, TimeoutError):
        await interaction.followup.send(
            "eJPT lab controller is currently unreachable. Ask a server lead.",
            ephemeral=True,
        )
        return
    if resp.get("ok"):
        last_grade_by_user[member.id] = time.monotonic()
    await interaction.followup.send(
        f"```\n{str(resp.get('output', 'Error'))[:1700]}\n```", ephemeral=True
    )


@client.event
async def on_ready() -> None:
    await tree.sync(guild=guild)
    print(f"Ready as {client.user}; guild command synced for {GUILD_ID}", flush=True)


client.run(DISCORD_TOKEN, log_handler=None)
