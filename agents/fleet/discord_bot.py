"""Discord control plane for the persistent fleet.

The bot uses the same DMONC Discord application/token as the Hermes gateway.
Commands are accepted only in the fleet channel (default #agents) and only from
the allow-listed user(s). Every command enqueues work for the supervisor; the
bot never runs kernel builds or edits the repository itself. Progress is posted
to a per-run thread, with a final summary in #agents.

No command pushes, merges, resets, deploys, commits, or applies patches.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import time
from pathlib import Path
from typing import Any

import discord

from . import config
from .cli import create_run, queue_status, report_for_run
from .queue import Queue
from .util import truncate, utc_now, write_json

TOKEN_ENV_KEYS = ("DISCORD_BOT_TOKEN", "DISCORD_BOT_")
DEFAULT_CHANNEL_ID = 1556545915735511050  # #agents
ALLOWED_USER_ENV = "DISCORD_ALLOWED_USERS"
PREFIX = "!fleet"
RUN_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,120}$")


def read_env() -> dict[str, str]:
    env_path = Path("/root/.hermes/.env")
    values: dict[str, str] = {}
    try:
        for line in env_path.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.strip().startswith("#"):
                key, value = line.split("=", 1)
                values[key.strip()] = value.strip().strip('"').strip("'")
    except OSError:
        pass
    # Process environment wins for values explicitly exported by the supervisor.
    for key, value in os.environ.items():
        if key in TOKEN_ENV_KEYS or key in ("DISCORD_ALLOWED_USERS", "FLEET_DISCORD_CHANNEL"):
            values[key] = value
    return values


def get_token() -> str | None:
    env = read_env()
    for key in TOKEN_ENV_KEYS:
        if env.get(key):
            return env[key]
    return None


def get_allowed_users() -> set[int]:
    env = read_env()
    raw = env.get(ALLOWED_USER_ENV, "")
    users = set()
    for part in raw.replace(" ", "").split(","):
        if part.isdigit():
            users.add(int(part))
    return users


def get_channel_id() -> int:
    raw = read_env().get("FLEET_DISCORD_CHANNEL", str(DEFAULT_CHANNEL_ID))
    try:
        return int(raw)
    except ValueError:
        return DEFAULT_CHANNEL_ID


def format_run_status(run: dict[str, Any]) -> str:
    lines = [
        f"**{run.get('run_id')}** — {run.get('status')}",
        f"kind: `{run.get('kind')}`",
        f"goal: {run.get('goal')}",
    ]
    return "\n".join(lines)


def format_status(status: dict[str, Any]) -> str:
    tasks = status.get("tasks", {})
    total = status.get("total_tasks", 0)
    lines = [
        "**Fleet status**",
        f"queue: `{status.get('db')}`",
        f"tasks: {total} {tasks if tasks else '{}'}",
        "",
        "**Runs**",
    ]
    runs = status.get("runs", [])
    if not runs:
        lines.append("  (none)")
    for run in runs:
        lines.append(
            f"  • `{run['run_id']}` [{run.get('kind')}] **{run.get('status')}** fixes={run.get('fix_count')}"
        )
        if run.get("goal"):
            lines.append(f"    {run['goal'][:240]}")
    lines += ["", "**Workers**"]
    workers = status.get("workers", [])
    if not workers:
        lines.append("  (none registered)")
    for worker in workers:
        lines.append(
            f"  • `{worker.get('name')}` role={worker.get('role')} status={worker.get('status')} pid={worker.get('pid')}"
        )
    return "\n".join(lines)


def format_workers(workers: list[dict[str, Any]]) -> str:
    if not workers:
        return "No workers registered."
    lines = ["**Fleet workers**"]
    for worker in workers:
        lines.append(
            f"• `{worker.get('name')}` — role={worker.get('role')} status={worker.get('status')} pid={worker.get('pid')}"
        )
    return "\n".join(lines)


class FleetBot(discord.Client):
    def __init__(self) -> None:
        intents = discord.Intents.default()
        intents.message_content = True
        intents.guilds = True
        intents.messages = True
        super().__init__(intents=intents)
        self.queue = Queue()
        self.channel_id = get_channel_id()
        self.allowed_users = get_allowed_users()
        self.last_event_id = int(self.queue.get_bot_state("last_event_id", 0) or 0)
        self.run_threads: dict[str, int] = {}
        self.last_run_status: dict[str, str] = {}
        self.default_channel: discord.TextChannel | None = None
        self.poll_task: asyncio.Task | None = None
        # Local test harness only: the test bot can post commands as itself so
        # the Discord ingress/thread/progress path can be exercised without a
        # second user account. Production runs leave this unset.
        self.self_test = os.environ.get("FLEET_DISCORD_SELF_TEST") == "1"

    # ---------------------------------------------------------------- helpers
    def _is_control_channel(self, message: discord.Message) -> bool:
        if message.author.bot:
            return False
        channel = message.channel
        if channel.id == self.channel_id:
            return True
        if isinstance(channel, discord.Thread) and channel.parent_id == self.channel_id:
            return True
        return False

    def _allowed(self, user_id: int) -> bool:
        if self.self_test and self.user is not None and user_id == self.user.id:
            return True
        return not self.allowed_users or user_id in self.allowed_users

    async def _fetch_thread(self, run_id: str) -> discord.Thread | None:
        raw = self.queue.get_bot_state(f"thread:{run_id}")
        if not raw:
            return None
        try:
            channel = await self.fetch_channel(int(raw))
            if isinstance(channel, discord.Thread):
                return channel
        except (discord.NotFound, discord.Forbidden, ValueError):
            pass
        return None

    async def _ensure_thread(self, run_id: str, kickoff: discord.Message) -> discord.abc.Messageable:
        existing = await self._fetch_thread(run_id)
        if existing is not None:
            self.run_threads[run_id] = existing.id
            return existing
        try:
            thread = await kickoff.create_thread(
                name=f"fleet {run_id}"[:100],
                auto_archive_duration=discord.ThreadArchiveDuration.one_day,
            )
            self.queue.set_bot_state(f"thread:{run_id}", str(thread.id))
            self.run_threads[run_id] = thread.id
            return thread
        except (discord.Forbidden, discord.NotFound, AttributeError) as exc:
            print(f"[fleet-bot] thread creation failed for {run_id}: {exc}; using channel", flush=True)
            return kickoff.channel

    async def _post_run_start(self, run_id: str, run: dict[str, Any], kickoff: discord.Message) -> None:
        thread = await self._ensure_thread(run_id, kickoff)
        text = (
            f"🚀 **Fleet run `{run_id}` started**\n"
            f"kind: `{run.get('kind')}` • roles: {', '.join(run.get('roles') or [])}\n"
            f"base: `{str(run.get('base_commit'))[:12]}`\n"
            f"goal: {run.get('goal')}\n\n"
            f"Progress will appear in this thread. The main repository is not committed, pushed, merged, or reset."
        )
        try:
            await thread.send(text)
        except discord.Forbidden:
            await kickoff.channel.send(text)

    async def _post_final(self, run_id: str, report: dict[str, Any], kickoff: discord.Message | None = None) -> None:
        if kickoff is None:
            kickoff = type("K", (), {"channel": self.default_channel})()
        thread = await self._fetch_thread(run_id)
        target = thread or kickoff.channel
        status = report.get("status", "unknown")
        icon = "✅" if status == "completed" else "❌"
        lines = [
            f"{icon} **Fleet run `{run_id}` — {status}**",
            f"goal: {report.get('goal')}",
            "",
            "**Tasks**",
        ]
        for task in report.get("tasks", []):
            mark = "✅" if task.get("status") == "succeeded" else "❌"
            lines.append(
                f"{mark} `{task['id']}` {task.get('role')} — {task.get('status')} "
                f"(attempts {task.get('attempts')}): {str(task.get('summary') or task.get('error') or '')[:300]}"
            )
        if report.get("patches"):
            lines += ["", "**Patches**"]
            for patch in report["patches"]:
                lines.append(f"• `{patch['path']}` ({patch['bytes']} bytes, sha256 `{patch['sha256'][:16]}...`)")
        if report.get("tests"):
            lines += ["", "**Tests**"]
            for test in report["tests"][:12]:
                lines.append(f"{'✅' if test.get('ok') else '❌'} {test.get('name')}: {str(test.get('detail', ''))[:300]}")
        if report.get("boot"):
            lines.append(f"\nBoot smoke: requested={report['boot'].get('requested')} ok={report['boot'].get('ok')}")
        lines += [
            "",
            "Safety: no commit, push, merge, reset, or deploy was performed by the fleet.",
            f"Main repo dirty now: `{report.get('dirty_now')}`",
            f"Run directory: `{report.get('evidence', {}).get('run_dir')}`",
        ]
        payload = "\n".join(lines)
        try:
            await target.send(payload[:1900])
        except discord.Forbidden:
            pass
        # Also post a compact summary in the main channel with a thread link.
        try:
            channel = kickoff.channel if kickoff is not None else self.default_channel
            if channel is None:
                channel = self.get_channel(self.channel_id)
            thread_obj = await self.fetch_channel(self.run_threads[run_id]) if run_id in self.run_threads else None
            link = thread_obj.jump_url if thread_obj else None
            summary = f"{icon} run `{run_id}` **{status}** — {len(report.get('tasks', []))} task(s), {len(report.get('patches', []))} patch(es)."
            if link:
                summary += f" <#{thread_obj.id}>"
            if channel is not None:
                await channel.send(summary[:1900])
        except (discord.Forbidden, AttributeError, ValueError):
            pass
        # Attach the report when available.
        report_md = config.run_dir(run_id) / "report.md"
        if report_md.exists():
            try:
                await target.send(file=discord.File(report_md))
            except (discord.Forbidden, discord.HTTPException):
                pass

    # ---------------------------------------------------------------- lifecycle
    async def setup_hook(self) -> None:
        self.poll_task = asyncio.create_task(self._poll_events(), name="fleet-progress")

    async def on_ready(self) -> None:
        self.default_channel = self.get_channel(self.channel_id)
        print(f"[fleet-bot] ready as {self.user} (id={self.user.id if self.user else '?'})", flush=True)
        print(f"[fleet-bot] channel={self.channel_id} allowed_users={sorted(self.allowed_users)}", flush=True)
        # Try to restore thread IDs for recent runs.
        for run in self.queue.stats()["runs"][:50]:
            run_id = run["run_id"]
            thread = await self._fetch_thread(run_id)
            if thread is not None:
                self.run_threads[run_id] = thread.id
        # One-time online notice.
        if not self.queue.get_bot_state("announced_online"):
            channel = self.get_channel(self.channel_id)
            if channel is not None:
                try:
                    await channel.send(
                        "🧵 **Sourcery fleet control online.** Use `!fleet help` in this channel. "
                        "Commands are limited to the allow-listed user. No push/merge/reset/deploy."
                    )
                except discord.Forbidden:
                    pass
            self.queue.set_bot_state("announced_online", utc_now())

    async def on_message(self, message: discord.Message) -> None:
        if not self._is_control_channel(message):
            return
        if not self._allowed(message.author.id):
            print(f"[fleet-bot] ignored unauthorized command from {message.author.id}", flush=True)
            return
        content = (message.content or "").strip()
        if not content.startswith(PREFIX):
            return
        await self._handle(message, content)

    async def _handle(self, message: discord.Message, content: str) -> None:
        body = content[len(PREFIX):].strip()
        parts = body.split(None, 1)
        command = parts[0].lower() if parts else ""
        rest = parts[1].strip() if len(parts) > 1 else ""
        try:
            if command in ("help", "commands"):
                await message.channel.send(
                    "**Fleet commands**\n"
                    "`!fleet status` — queue/runs/workers\n"
                    "`!fleet prototype` — 2-agent prototype run (architect+coder)\n"
                    "`!fleet full` — 5-agent run (architect+coder+reviewer+qa+security)\n"
                    "`!fleet add <goal>` — enqueue a full run with a goal label\n"
                    "`!fleet workers` — worker registrations\n"
                    "`!fleet pause` / `!fleet resume` — pause/resume new claims\n"
                    "`!fleet report <run_id>` — post the run report\n"
                    "`!fleet approve <run_id>` — record human approval (does not apply/merge)\n\n"
                    "The fleet does not push, merge, reset, deploy, or commit.",
                    allowed_mentions=discord.AllowedMentions.none(),
                )
                return
            if command == "status":
                await message.channel.send(format_status(queue_status())[:1900])
                return
            if command == "workers":
                q = Queue()
                try:
                    workers = q.workers()
                finally:
                    q.close()
                await message.channel.send(format_workers(workers)[:1900])
                return
            if command in ("pause", "resume"):
                q = Queue()
                try:
                    q.set_bot_state("paused", "1" if command == "pause" else "0")
                finally:
                    q.close()
                await message.channel.send(f"Fleet claims {'paused' if command == 'pause' else 'resumed'}.")
                return
            if command in ("prototype", "full"):
                kind = config.MODE_PROTOTYPE if command == "prototype" else config.MODE_FULL
                roles = ["architect", "coder"] if kind == config.MODE_PROTOTYPE else None
                run = create_run(
                    f"Sourcery fleet {kind} run: " + ("two-agent prototype" if kind == config.MODE_PROTOTYPE else "five-agent full pipeline"),
                    kind=kind,
                    roles=roles,
                )
                await self._post_run_start(run["run_id"], run, message)
                await message.channel.send(
                    f"Queued `{run['run_id']}`. Progress is in the run thread; reply `!fleet report {run['run_id']}` for the final report."
                )
                return
            if command == "add":
                if not rest:
                    await message.channel.send("Usage: `!fleet add <goal>`")
                    return
                run = create_run(rest, kind=config.MODE_FULL)
                await self._post_run_start(run["run_id"], run, message)
                await message.channel.send(
                    f"Queued full run `{run['run_id']}`. Progress is in the run thread."
                )
                return
            if command == "report":
                if not rest or not RUN_ID_RE.match(rest):
                    await message.channel.send("Usage: `!fleet report <run_id>`")
                    return
                report = report_for_run(rest)
                await self._post_final(rest, report, message)
                return
            if command == "approve":
                if not rest or not RUN_ID_RE.match(rest):
                    await message.channel.send("Usage: `!fleet approve <run_id>`")
                    return
                q = Queue()
                try:
                    run = q.get_run(rest)
                    if run is None:
                        await message.channel.send(f"Unknown run: `{rest}`")
                        return
                    q.set_bot_state(f"approved:{rest}", utc_now())
                    q.add_event(
                        run_id=rest,
                        task_id=None,
                        kind="human_approval",
                        message="human approval recorded",
                        data={"approved_at": utc_now()},
                    )
                finally:
                    q.close()
                await message.channel.send(
                    f"👍 Approval recorded for `{rest}`. The fleet still does not apply, commit, push, or merge; "
                    "review the patch and use an explicit human-controlled integration step."
                )
                return
            await message.channel.send(
                f"Unknown command `{command}`. Try `!fleet help`."
            )
        except Exception as exc:  # noqa: BLE001
            print(f"[fleet-bot] command error: {type(exc).__name__}: {exc}", flush=True)
            try:
                await message.channel.send(f"⚠️ Fleet command error: `{type(exc).__name__}`")
            except discord.Forbidden:
                pass

    # ---------------------------------------------------------------- progress
    def _event_message(self, event: dict[str, Any]) -> str | None:
        kind = event.get("kind")
        task_id = event.get("task_id") or ""
        data = event.get("data") or {}
        if kind == "task_started":
            return f"🔧 `{task_id}` claimed ({data.get('worker')}, attempt {data.get('attempt')})"
        if kind == "task_finished":
            result = data.get("result") or {}
            verdict = result.get("verdict", "fail")
            icon = "✅" if verdict == "pass" else "❌"
            return f"{icon} `{task_id}` {result.get('kind', '')} {verdict}: {str(result.get('summary', ''))[:500]}"
        if kind == "downstream_enqueued":
            return "➡️ queued downstream: reviewer, qa, security"

        if kind == "repair_enqueued":
            return f"🔁 repair queued (fix {data.get('fix_count')}/{data.get('max_fixes')})"
        if kind == "lease_recovered":
            return f"♻️ expired lease requeued: `{task_id}`"
        if kind == "human_approval":
            return "👍 Human approval recorded"
        if kind == "run_failed":
            return f"❌ run failure: {str(event.get('message', ''))[:1000]}"
        return None

    async def _poll_events(self) -> None:
        await self.wait_until_ready()
        while not self.is_closed():
            try:
                events = self.queue.events_since(self.last_event_id, limit=200)
                for event in events:
                    self.last_event_id = int(event["id"])
                    self.queue.set_bot_state("last_event_id", str(event["id"]))
                    text = self._event_message(event)
                    if not text:
                        continue
                    run_id = event.get("run_id")
                    if not run_id:
                        continue
                    thread = await self._fetch_thread(run_id)
                    if thread is not None:
                        try:
                            await thread.send(truncate(text, 1900))
                        except discord.Forbidden:
                            pass
                # Post a final summary when a run becomes terminal.
                q = Queue()
                try:
                    for run in q.stats()["runs"][:20]:
                        run_id = run["run_id"]
                        status = run.get("status")
                        if status in ("completed", "failed", "blocked", "cancelled"):
                            if self.last_run_status.get(run_id) != status:
                                report = report_for_run(run_id)
                                await self._post_final(run_id, report, kickoff=None)
                                self.last_run_status[run_id] = status
                finally:
                    q.close()
            except Exception as exc:  # noqa: BLE001
                print(f"[fleet-bot] poll error: {type(exc).__name__}: {exc}", flush=True)
            await asyncio.sleep(2.0)


async def main() -> None:
    token = get_token()
    if not token:
        print("[fleet-bot] DISCORD_BOT_TOKEN missing; refusing to start", flush=True)
        raise SystemExit(2)
    bot = FleetBot()
    await bot.start(token)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        raise SystemExit(0)