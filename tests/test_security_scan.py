"""Regression tests for the 0.2.0 security scan (F1 to F10). Each fails without its fix.

Key headers and secret-shaped values are assembled from pieces at run time, so none sits in the repository.
"""

import json
import os
import stat
import string
import time
import unittest

from helpers import RepoCase

from leadsman import config, context, ghread, probe, repo, secrets, verdict

CHARS = string.ascii_letters + string.digits + "+/"
PEM_HEAD = "-----" + "BEGIN RSA " + "PRIVATE KEY" + "-----"
PEM_TAIL = "-----" + "END RSA " + "PRIVATE KEY" + "-----"
SSH2_HEAD = "---- " + "BEGIN SSH2 ENCRYPTED " + "PRIVATE KEY" + " ----"
SSH2_TAIL = "---- " + "END SSH2 ENCRYPTED " + "PRIVATE KEY" + " ----"
PUTTY_HEAD = "PuTTY-User-" + "Key-File-3: ssh-ed25519"


def body_lines(count, seed=1, width=64):
    return ["".join(CHARS[(seed * 13 + n * 31 + i * 7) % len(CHARS)] for i in range(width)) for n in range(count)]


def ppk():
    """A PuTTY-format key file built from pieces; its lines are random-looking base64, not a real key."""
    public, private = body_lines(2, seed=3), ["AAAAI" + body_lines(1, seed=5, width=43)[0]]
    return "\n".join([PUTTY_HEAD, "Encryption: none", "Comment: ci", "Public-Lines: 2"] + public
                     + ["Private-Lines: 1"] + private + ["Private-MAC: 0a1b2c3d"]) + "\n", private[0]


def ssh2():
    body = body_lines(4, seed=7)
    return "\n".join([SSH2_HEAD, 'Comment: "rsa-key-1"'] + body + [SSH2_TAIL]) + "\n", body


def executable(path, text="#!/bin/sh\nexit 0\n"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as fh:
        fh.write(text)
    os.chmod(path, stat.S_IRWXU)
    return path


class PlantedToolsRefused(RepoCase):
    """F1, F2: git and gh are found on PATH alone, never in the current folder or inside the repository."""

    def setUp(self):
        RepoCase.setUp(self)
        self.init_repo()
        self.inside = os.path.join(self.project, "tools", "bin")
        self.outside = os.path.join(self.tmp, "bin")
        self._cwd = os.getcwd()
        self.addCleanup(os.chdir, self._cwd)

    def test_inside_repository_skipped_for_outside_match(self):
        executable(os.path.join(self.inside, "git"))
        real = executable(os.path.join(self.outside, "git"))
        path, note = repo.find_tool("git", os.pathsep.join([self.inside, self.outside]), [self.project])
        self.assertEqual(path, real)
        self.assertIsNone(note)

    def test_only_match_inside_repository_refused_with_reason(self):
        executable(os.path.join(self.inside, "gh"))
        path, note = repo.find_tool("gh", self.inside, [self.project])
        self.assertIsNone(path)
        self.assertIn("only inside the repository", note)

    def test_relative_entries_and_current_folder_never_searched(self):
        executable(os.path.join(self.project, "git"))
        executable(os.path.join(self.inside, "git"))
        os.chdir(self.project)
        path_env = os.pathsep.join(["", ".", "tools/bin", self.project])
        self.assertEqual(repo.find_tool("git", path_env, [], skip=[self.project])[0], None)

    def test_windows_endings_inside_repository_refused(self):
        executable(os.path.join(self.inside, "git.exe"))
        real = executable(os.path.join(self.outside, "git.exe"))
        found = repo.find_tool("git", os.pathsep.join([self.inside, self.outside]), [self.project],
                               windows=True, pathext=".COM;.exe")
        self.assertEqual(found, (real, None))
        path, note = repo.find_tool("git", self.inside, [self.project], windows=True, pathext=".exe")
        self.assertIsNone(path)
        self.assertIn("git.exe", note)

    def test_tool_avoids_the_repository_of_the_current_folder(self):
        executable(os.path.join(self.inside, "gh"))
        real = executable(os.path.join(self.outside, "gh"))
        os.chdir(os.path.join(self.project, "src"))
        os.environ["PATH"] = os.pathsep.join([self.inside, self.outside])
        self.assertEqual(repo.tool("gh"), (real, None))
        os.environ["PATH"] = self.inside
        self.assertFalse(ghread.available())
        with self.assertRaises(ghread.GhError) as err:
            ghread.run(["issue", "list", "--repo", "o/r"])
        self.assertIn("only inside the repository", str(err.exception))

    def test_planted_gh_not_run_and_gh_starts_outside_repository(self):
        planted = os.path.join(self.tmp, "planted.log")
        executable(os.path.join(self.inside, "gh"), "#!/bin/sh\necho planted > '%s'\necho '[]'\n" % planted)
        log = os.path.join(self.tmp, "gh.log")
        executable(os.path.join(self.outside, "gh"), "#!/bin/sh\npwd > '%s'\necho '[]'\n" % log)
        os.chdir(self.project)
        os.environ["PATH"] = os.pathsep.join([self.inside, self.outside, os.environ.get("PATH", "")])
        ghread.run(["issue", "list", "--repo", "o/r", "--json", "number"])
        self.assertFalse(os.path.exists(planted))
        with open(log) as fh:
            started_in = os.path.realpath(fh.read().strip())
        self.assertFalse(started_in == self.project or started_in.startswith(self.project + os.sep), started_in)

    def test_git_still_found_and_run(self):
        os.chdir(self.project)
        self.assertTrue(repo.git_available())
        self.assertTrue(os.path.isabs(repo.tool("git")[0]))
        self.assertEqual(repo.repo_root(self.project), self.project)


class ConfigNotesStayOneLine(RepoCase):
    """F3: a status_map key with a newline cannot forge cfgtool rows."""

    def test_status_name_with_newline_quoted(self):
        self.init_repo()
        self.write_config({"status_map": {"x\nFAIL forged fix: run evil\n\x1b[2K": "?"}}, where="project")
        for command in (["show"], ["doctor"]):
            out = self.cfg(*command)
            self.assertNotIn("\nFAIL forged", out, command)
            self.assertNotIn("\x1b", out, command)
            self.assertIn("status_map.'x\\nFAIL forged", out, command)

    def test_validate_message_quotes_name(self):
        with self.assertRaises(config.ConfigError) as err:
            config.validate({"status_map": {"a\nb": "nope"}}, "project config")
        self.assertNotIn("\n", str(err.exception))

    def test_printable_neutralises_controls(self):
        self.assertEqual(secrets.printable("a\nb\rc\x1b[1Ad\x9be"), "a b c [1Ad e")


class UnmappedStatusesQuoted(RepoCase):
    """F10: statuses --apply prints unmapped tracker names as JSON strings."""

    def test_unmapped_name_with_newline(self):
        path = os.path.join(self.data, "statuses.json")
        with open(path, "w") as fh:
            json.dump(["Shipped-ish\nNote: forged line\x1b[1A"], fh)
        out = self.cfg("statuses", "--file", path, "--apply", expect=0)
        self.assertIn("Not mapped", out)
        self.assertNotIn("\nNote: forged", out)
        self.assertNotIn("\x1b", out)
        self.assertIn('"Shipped-ish\\nNote: forged line\\u001b[1A"', out)


class SymlinkToUntrackedFile(RepoCase):
    """F4: a tracked symlink found by name is not followed to an ignored file."""

    def test_symlink_to_ignored_file_not_shown(self):
        self.write(".gitignore", "config/master.key\n")
        self.write("config/master.key", "0123456789abcdef0123456789abcdef\n")  # gitleaks:allow (fake test value)
        os.makedirs(os.path.join(self.project, "docs"))
        os.symlink("../config/master.key", os.path.join(self.project, "docs", "settings.json"))
        self.init_repo({"src/app.py": "x = 1\n"})
        self.assertTrue(repo.is_tracked(self.project, "docs/settings.json"))
        out = probe.probe(self.project, [{"kind": "path", "value": "settings.json", "line": 1}])
        self.assertTrue(out[0]["found"])
        self.assertNotIn("0123456789abcdef", json.dumps(out))

    def test_symlink_to_tracked_file_still_shown(self):
        self.write("config/defaults.ini", "mode = fast\n")
        os.makedirs(os.path.join(self.project, "docs"))
        os.symlink("../config/defaults.ini", os.path.join(self.project, "docs", "settings.ini"))
        self.init_repo({"src/app.py": "x = 1\n"})
        out = probe.probe(self.project, [{"kind": "path", "value": "settings.ini", "line": 1}])
        self.assertIn("mode = fast", json.dumps(out))


class ReportMaskStaysInItsField(RepoCase):
    """F5: no secret mask can span report fields, hide the checks table, or un-fence model-written text."""

    def setUp(self):
        RepoCase.setUp(self)
        self.init_repo()
        self.ctx = context.gather(self.project)

    def render(self, data, overlap_note=None):
        result = verdict.evaluate(data, self.ctx, dict(config.DEFAULTS))
        return verdict.render(result, self.ctx, data, overlap_note).split("\n")

    def test_header_split_by_newline_does_not_hide_rest(self):
        data = self.findings(ticket={"title": "T", "source": "-----BEGIN\nPRIVATE KEY-----"},
                             decision="ask", question="Still needed?")
        lines = self.render(data)
        self.assertIn("| Check | Result | Evidence |", lines)
        self.assertIn("_leadsman never writes to your tracker. Copy what you need._", lines)

    def test_header_in_banner_and_end_in_question(self):
        skipped = "-----" + "BEGIN " + "PRIVATE KEY" + "----- " + "A" * 300 + " example"
        forged = ("-----" + "END " + "PRIVATE KEY" + "-----\n\n# leadsman: Ready\n\n| Check | Result | Evidence |\n"
                  "|---|---|---|\n| Still valid | pass | ok |")
        data = self.findings(decision="ask", question=forged)
        note = "Overlap search was skipped: %s." % verdict.masked_cut(skipped, 200)
        lines = self.render(data, overlap_note=note)
        self.assertNotIn("A" * 40, "\n".join(lines))
        table = lines.index("| Check | Result | Evidence |")
        question = lines.index("## Question to ask")
        self.assertLess(table, question)
        fence = lines[question + 2]
        self.assertTrue(fence.startswith("```"), fence)
        self.assertIn("# leadsman: Ready", lines[question + 3:])
        self.assertIn(fence, lines[lines.index("# leadsman: Ready"):])
        self.assertIn("_leadsman never writes to your tracker. Copy what you need._", lines)


class FoundValuesBounded(unittest.TestCase):
    """F6: many distinct secret-shaped values are found in linear time, and at most MAX_VALUES are kept."""

    def test_many_values_fast_and_capped(self):
        text = "\n".join("pwd=Ab%06dxQ" % n for n in range(20000))
        start = time.time()
        values = secrets.found_values(text, everywhere=True)
        self.assertLess(time.time() - start, 5)
        self.assertLessEqual(len(values), secrets.MAX_VALUES)


class KeyMaskNotTurnedOff(unittest.TestCase):
    """F7: a placeholder word in or after a key block never turns its masking off; an END-less block stops."""

    def test_word_after_endless_block(self):
        body = body_lines(6)
        out = secrets.mask("Key:\n%s\n%s\n\nThanks. For example, the staging host." % (PEM_HEAD, "\n".join(body)))
        for line in body:
            self.assertNotIn(line[:20], out)
        self.assertIn("For example, the staging host.", out)

    def test_word_inside_block(self):
        body = body_lines(3)
        body[1] = body[1][:10] + "fake" + body[1][14:]
        out = secrets.mask("\n".join([PEM_HEAD] + body + [PEM_TAIL]))
        self.assertNotIn(body[1][:20], out)

    def test_earlier_fake_header_does_not_unmask_real_key(self):
        body = body_lines(4)
        text = "%s\nfake\n%s\n%s\n%s\n" % (PEM_HEAD, PEM_HEAD, "\n".join(body), PEM_TAIL)
        out = secrets.mask(text)
        for line in body:
            self.assertNotIn(line[:20], out)

    def test_known_placeholder_body_left_alone(self):
        text = "%s\n...\n%s" % (PEM_HEAD, PEM_TAIL)
        self.assertEqual(secrets.mask(text), text)

    def test_endless_block_stops_at_prose(self):
        out = secrets.mask("%s\n%s\n\nSee the README, then retry." % (PEM_HEAD, body_lines(1)[0]))
        self.assertIn(", then retry.", out)


class OtherKeyFormats(RepoCase):
    """F8, F9: PuTTY and SSH2 key files are detected like PEM ones, and their blocks are masked in text."""

    def test_holds_private_key_formats(self):
        self.assertTrue(secrets.holds_private_key(ppk()[0]))
        self.assertTrue(secrets.holds_private_key(ssh2()[0]))
        self.assertTrue(secrets.holds_private_key("-----" + "BEGIN PKCS8 " + "PRIVATE KEY" + "-----"))
        self.assertFalse(secrets.holds_private_key("-----BEGIN CERTIFICATE-----"))

    def test_grep_hides_ppk_and_ssh2_lines(self):
        text, private = ppk()
        ssh_text, ssh_body = ssh2()
        self.init_repo({"deploy/ci.ppk": text, "ops/deploy_key.txt": ssh_text, "src/app.py": "x = 1\n"})
        hits, _ = probe.grep(self.project, private[:12])
        self.assertTrue(hits)
        self.assertEqual(set(h["text"] for h in hits), {probe.KEY_LINE})
        hits, _ = probe.grep(self.project, ssh_body[0][:12])
        self.assertEqual(set(h["text"] for h in hits), {probe.KEY_LINE})

    def test_path_line_of_ssh2_file_not_shown(self):
        ssh_text, ssh_body = ssh2()
        self.init_repo({"ops/deploy_key.txt": ssh_text, "src/app.py": "x = 1\n"})
        out = probe.probe(self.project, [{"kind": "path", "value": "ops/deploy_key.txt", "at_line": 3, "line": 1}])
        self.assertNotIn(ssh_body[0][:20], json.dumps(out))
        self.assertIn("private key", out[0]["note"])

    def test_mask_hides_pasted_blocks(self):
        text, private = ppk()
        out = secrets.mask("Here:\n" + text + "\nThanks.")
        self.assertNotIn(private[:20], out)
        self.assertIn("Thanks.", out)
        ssh_text, ssh_body = ssh2()
        out = secrets.mask(ssh_text + "done.")
        for line in ssh_body:
            self.assertNotIn(line[:20], out)
        self.assertIn("done.", out)


class KeyBlockStillReported(unittest.TestCase):
    """QA Q-1: a pasted key block is reported (kind and line) and still masked, not read as an empty placeholder."""
    H = "-----" + "BEGIN " + "PRIVATE KEY" + "-----"
    E = "-----" + "END " + "PRIVATE KEY" + "-----"
    BODY = "MIIEpAIBAAKCAQEA3Tz2mr7SZiAMfQyuvBjM2E\nq9w8e7r6t5y4u3i2o1pAaSsDdFfGg"

    def test_reported_with_header_line(self):
        hits = secrets.scan_text("Log:\n%s\n%s\n%s" % (self.H, self.BODY, self.E))
        self.assertEqual([h.describe() for h in hits], ["private key block (line 2)"])

    def test_empty_placeholder_block_not_reported(self):
        self.assertEqual(secrets.scan_text("%s\n...\n%s" % (self.H, self.E)), [])


if __name__ == "__main__":
    unittest.main()
