# Discord bot and notifications

Purpose: give SAMCROS a single place for build/release announcements and a
small command surface, without giving the bot any access to the kernel or to
developer machines.

## Components

1. `discord-bot` — a Discord bot process (gateway connection) that owns slash
   commands and reads a small JSON status file written by the build/CI side.
2. CI webhook (optional) — posts pipeline results straight to a channel, no
   bot process involved. Prefer this for noisy build output.

Keep them separate so a webhook outage never takes the bot down, and the bot
never needs repository write access.

## Environment

Copy `.env.example` to `.env` and fill in. `.env` is gitignored; `.env.example`
is the committed template.

| Variable | Required | Purpose |
| --- | --- | --- |
| `DISCORD_BOT_TOKEN` | yes | Bot token from the Discord app. Never commit. |
| `DISCORD_APP_ID` | yes | Application ID, for command registration. |
| `DISCORD_GUILD_ID` | no | Guild for instant command sync during development. |
| `DISCORD_ENGINEERING_CHANNEL_ID` | no | Default channel for status posts. |
| `CI_WEBHOOK_URL` | no | Incoming webhook for CI results. |

## Commands (v1)

- `/status` — last kernel build result, test counts, and declared version.
- `/build` — trigger a documented build script if the host allows it; otherwise
  return "builds are triggered from CI only".
- `/version` — declared SAMCROS version from `system/profiles/profiles.json`.

The bot reads `system/profiles/profiles.json` from an explicit path or from a
synced copy; it does not clone or execute repository code.

## Security rules

- Bot token and webhook URL live in `.env` only; never in messages, logs, or
  commit messages.
- Default permission is read-only. Any command that can start builds or push
  requires an explicit allowlist of Discord user IDs and must say what it will
  do before doing it.
- The bot has no access to the kernel, `/dev` ports, or hardware. If a future
  feature needs that, it goes through a privileged host service with its own
  audit trail, not through the bot.
- Redact token values in all logs; log command names and user IDs only.
- Respect Discord rate limits: one message per result, batched updates, no
  per-test chatter.

## Rollout

1. Webhook-only posting from CI (no bot process, no credentials beyond the
   webhook URL). Verify messages arrive and failures are visible.
2. Bot with `/status` and `/version`, read-only, one guild.
3. Add `/build` only after the build script is idempotent and logged.
4. Add Sourcery/review integration only after deciding whether it is a GitHub
   App webhook or a Discord-side process; those have different auth and
   retry semantics. Document the choice in `docs/decisions/`.

## Open questions for the owner

- Which Sourcery product/integration this is (review bot, CI agent, or custom
  bot), and whether it acts on GitHub or Discord.
- Whether `/build` may trigger builds on a developer machine or must stay in CI.
- Which channel and role should receive release notes versus failures.