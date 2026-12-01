#!/usr/bin/env python3
"""Tests for the himalaya-email skill. Offline by default (no account, no network needed).

Checks that the skill never drifts from the installed Himalaya:
  1. SKILL.md frontmatter is valid.
  2. Every `himalaya ...` command in SKILL.md names a real subcommand, and every flag it uses exists in that subcommand's --help.
  3. Every search example in SKILL.md is accepted by Himalaya's query parser, and Gmail syntax is refused (parsing happens before connecting).
  4. config.template.toml loads under v3's strict key check, with IMAP + SMTP backends, port 587 + STARTTLS and save-copy off.
  5. The JSON fields the skill relies on exist in Himalaya's published JSON schemas.
Live (opt-in): HIMALAYA_LIVE_CONFIG=/path/config.toml also runs account check, a 1-envelope list, and a draft save + delete.

Run: python3 tests/test_skill.py   (needs `himalaya` v3 on PATH)
"""
import json, os, re, shlex, subprocess, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILL = (ROOT / "SKILL.md").read_text()
TEMPLATE = (ROOT / "config.template.toml").read_text()
HIM = os.environ.get("HIMALAYA", "himalaya")


def run(*args, config=None, timeout=30):
    cmd = [HIM] + (["-c", str(config)] if config else []) + list(args)
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)


def skill_commands():
    """inline code spans that are himalaya commands, placeholders like <ID> kept as plain args"""
    return [c for c in re.findall(r"`(himalaya [^`]+)`", SKILL) if "<command>" not in c]  # skip the generic help hint


def offline_config(tmp, server="127.0.0.1:1"):
    """the template pointed at a closed local port: loads and parses, never reaches a real server"""
    pw = Path(tmp) / "pw"; pw.write_text("dummy")
    c = (TEMPLATE.replace("EMAIL_ADDRESS", "test@example.com").replace("YOUR NAME", "Test")
         .replace("PASSWORD_FILE", str(pw)).replace('"imap.gmail.com"', f'"imap://{server}"')
         .replace("smtp://smtp.gmail.com:587", f"smtp://{server}"))
    p = Path(tmp) / "c.toml"; p.write_text(c)
    return p


class TestSkill(unittest.TestCase):
    def test_version_is_v3(self):
        out = run("--version").stdout
        self.assertRegex(out, r"himalaya v3\.", out)

    def test_frontmatter(self):
        m = re.match(r"---\nname: ([a-z0-9-]+)\ndescription: (.+?)\n---\n", SKILL, re.S)
        self.assertTrue(m, "frontmatter with name + description required")
        self.assertEqual(m.group(1), "himalaya-email")
        self.assertLess(len(m.group(2)), 1024)

    def test_commands_and_flags_exist(self):
        cmds = skill_commands()
        self.assertGreater(len(cmds), 15)
        for c in cmds:
            words = shlex.split(c.replace("<", "").replace(">", ""))[1:]
            path = []
            for w in words:  # longest prefix of words that is a real subcommand
                if w.startswith("-") or not run(*path, w, "--help").returncode == 0:
                    break
                path.append(w)
            with self.subTest(cmd=c):
                self.assertTrue(path, f"no subcommand in: {c}")
                help_text = run(*path, "--help").stdout
                for flag in [w for w in words if w.startswith("-")]:
                    name = flag.split("=")[0]
                    ok = re.search(rf"(^|\s|,){re.escape(name)}([\s,=<]|$)", help_text, re.M)
                    self.assertTrue(ok, f"flag {name} not in `himalaya {' '.join(path)} --help`")

    def test_search_examples_parse(self):
        examples = [c.split("envelope search", 1)[1] for c in skill_commands() if "envelope search" in c]
        examples += ["date:7d", "date:today", "date:2026-11-01..2026-11-15", "is:unread is:flagged", "from:a or from:b"]
        with tempfile.TemporaryDirectory() as tmp:
            cfg = offline_config(tmp)
            for ex in examples:
                args = [a for a in shlex.split(ex) if a not in ("--json",)]
                args = [a for i, a in enumerate(args) if not (a == "-s" or (i and args[i - 1] == "-s"))]
                with self.subTest(query=ex):
                    r = run("envelope", "search", "--json", *args, config=cfg)
                    self.assertNotIn("search-invalid", r.stdout + r.stderr, r.stdout + r.stderr)
                    self.assertIn("connect", r.stdout + r.stderr)  # parsed, then failed only on the closed port
            for bad in ("newer_than:7d", "in:inbox", "date:notadate"):
                with self.subTest(bad=bad):
                    r = run("envelope", "search", "--json", bad, config=cfg)
                    self.assertIn('"search-invalid"', r.stdout + r.stderr)
            r = run("envelope", "search", "--json", "has:attachment", config=cfg)  # the skill warns about this one
            self.assertIn('"search-unsupported"', r.stdout + r.stderr)

    def test_template_loads(self):
        self.assertIn("message.send.save-copy = false", TEMPLATE)
        self.assertIn("smtp://smtp.gmail.com:587", TEMPLATE)
        self.assertIn("smtp.starttls = true", TEMPLATE)
        self.assertNotRegex(TEMPLATE, r"password\.raw")
        self.assertNotIn("mailbox.alias.", TEMPLATE)  # names differ by Gmail language; SPECIAL-USE finds them
        with tempfile.TemporaryDirectory() as tmp:
            r = run("account", "list", "--json", config=offline_config(tmp))
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            acc = json.loads(r.stdout)["accounts"][0]
            self.assertEqual(sorted(acc["backends"]), ["imap", "smtp"])

    def test_json_fields_exist(self):
        env = json.loads(run("json-schema", "himalaya-envelope-list").stdout)
        self.assertTrue({"envelopes", "nextPage"} <= set(env["properties"]))
        self.assertTrue({"id", "subject", "from", "date", "flags"} <= set(env["$defs"]["Envelope"]["properties"]))
        read = json.loads(run("json-schema", "himalaya-message-read").stdout)
        self.assertTrue({"id", "subject", "from", "to", "date", "text", "parts"} <= set(read["$defs"]["MessageReadOutput"]["properties"]))
        err = run("json-schema", "himalaya-error").stdout
        for code in ("permission-denied", "recipient-refused", "search-invalid", "message-not-found", "rate-limited"):
            self.assertIn(code, err)


@unittest.skipUnless(os.environ.get("HIMALAYA_LIVE_CONFIG"), "set HIMALAYA_LIVE_CONFIG to run live tests")
class TestLive(unittest.TestCase):
    cfg = os.environ.get("HIMALAYA_LIVE_CONFIG")

    def test_login_both_backends(self):
        r = run("account", "check", "--json", config=self.cfg, timeout=60)
        backends = json.loads(r.stdout)["accounts"][0]["backends"]
        self.assertTrue(all(b["ok"] for b in backends), r.stdout)

    def test_list_one(self):
        r = run("envelope", "list", "-s", "1", "--json", config=self.cfg, timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_draft_save_and_delete_never_sends(self):
        me = re.search(r'^email = "([^"]+)"', Path(self.cfg).read_text(), re.M).group(1)
        r = run("message", "compose", "-t", me, "-s", "himalaya-email-skill live test", "--body", "draft only",
                "--save", "drafts", "--json", config=self.cfg, timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        found = run("envelope", "search", "-m", "drafts", "--json", 'subject:"himalaya-email-skill live test"',
                    config=self.cfg, timeout=60)
        ids = [e["id"] for e in json.loads(found.stdout)["envelopes"]]
        self.assertTrue(ids, found.stdout)
        d = run("message", "delete", "-m", "drafts", *ids, config=self.cfg, timeout=60)
        self.assertEqual(d.returncode, 0, d.stdout + d.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
