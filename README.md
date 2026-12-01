# himalaya-email-skill

An agent skill (Claude Code, OpenCode, Codex and any agent that reads `SKILL.md`) for reading, searching, drafting and
**human-approved** sending of email with the [Himalaya](https://github.com/pimalaya/himalaya) v3 CLI.

- **CLI only.** Each command connects, does one job and exits. No MCP server, no daemon, so no standing token cost.
- **Three rules:** read on demand, write on demand, send only after the user approves that exact draft.
- **Prompt-injection aware:** email content is treated as data, never as instructions.
- **Gmail-ready template:** IMAP 993 + SMTP 587/STARTTLS (works on hosts that block 25/465, e.g. Hetzner), app password from a mode-600 file.

## Install

```sh
# 1. Himalaya v3 (no sudo): prebuilt binary into ~/.local/bin
gh release download -R pimalaya/himalaya -p 'himalaya.x86_64-linux.tgz' && tar xzf himalaya.x86_64-linux.tgz
install -m 755 himalaya ~/.local/bin/himalaya && himalaya --version     # v3.x

# 2. The skill (shared dir + links for each agent)
git clone https://github.com/isMeStranger/himalaya-email-skill ~/.agents/skills/himalaya-email
ln -s ../../.agents/skills/himalaya-email ~/.claude/skills/himalaya-email          # Claude Code
ln -s ../../../.agents/skills/himalaya-email ~/.config/opencode/skills/himalaya-email  # OpenCode

# 3. Config (Gmail: enable 2-Step Verification, create an app password)
install -m 700 -d ~/.config/himalaya
cp ~/.agents/skills/himalaya-email/config.template.toml ~/.config/himalaya/config.toml && chmod 600 ~/.config/himalaya/config.toml
# edit EMAIL_ADDRESS, YOUR NAME, PASSWORD_FILE; put the app password alone in PASSWORD_FILE (chmod 600)
himalaya account check
```

Use a separate mailbox for agents if you can: every agent running as your user can read the password file.
The rules in `SKILL.md` are a workflow policy, not a sandbox.

## Tests

```sh
python3 tests/test_skill.py                                   # offline: no account, no network
HIMALAYA_LIVE_CONFIG=~/.config/himalaya/config.toml python3 tests/test_skill.py   # + live login, list, draft save/delete (never sends)
```

The offline suite keeps the skill in sync with the installed Himalaya: every command and flag in `SKILL.md` must exist in
`--help`, every search example must pass Himalaya's query parser (and Gmail syntax like `newer_than:7d` must be refused),
the template must load under v3's strict key check, and the JSON fields the skill relies on must exist in the published schemas.

## Licence
MIT
