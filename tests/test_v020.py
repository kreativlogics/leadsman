"""leadsman 0.2.0: unconfirmed fails stay visible, honest found-by-name evidence, history leads for renamed code."""

import json
import os
import unittest

from helpers import CHECK, RepoCase

from leadsman import config, context, probe, verdict


class UnconfirmedFail(RepoCase):
    """M1: a fail the script could not confirm still shows as a fail, and still blocks Ready."""

    def setUp(self):
        RepoCase.setUp(self)
        self.init_repo()
        self.ctx = context.gather(self.project)

    def run_verdict(self, data, ctx=None):
        ctx = ctx or self.ctx
        result = verdict.evaluate(data, ctx, dict(config.DEFAULTS))
        return result, verdict.render(result, ctx, data)

    def row(self, report, title):
        return next(line for line in report.splitlines() if line.startswith("| %s |" % title))

    def test_fail_without_evidence_rendered_as_not_confirmed(self):
        data = self.findings(check_references={"status": "fail", "summary": "no cmd_doctor function"},
                             decision="ask", question="Which function?")
        result, report = self.run_verdict(data)
        self.assertEqual(result["checks"]["references"]["status"], "unverified")
        self.assertEqual(result["checks"]["references"]["claimed"], "fail")
        row = self.row(report, "References true")
        self.assertIn("| fail (not confirmed) |", row)
        self.assertIn("no cmd_doctor function. No file:line evidence was confirmed, so this is the model's claim; "
                      "it still blocks Ready.", row)

    def test_fail_without_evidence_still_blocks_ready(self):
        data = self.findings(check_references={"status": "fail", "summary": "no cmd_doctor function"})
        with self.assertRaises(verdict.FindingsError) as err:
            verdict.evaluate(data, self.ctx, dict(config.DEFAULTS))
        self.assertIn("these checks fail: references", " ".join(err.exception.problems))

    def test_pass_and_warn_without_evidence_stay_unverified(self):
        for status in ("pass", "warn"):
            data = self.findings(check_valid={"status": status, "summary": "looks fine"},
                                 decision="ask", question="Still broken?")
            result, report = self.run_verdict(data)
            row = self.row(report, "Still valid")
            self.assertIn("| unverified |", row, status)
            self.assertNotIn("not confirmed", row, status)
            self.assertIn("unverified: no confirmed file:line evidence", row, status)

    def test_confirmed_fail_unchanged(self):
        data = self.findings(check_references={"status": "fail", "summary": "named wrong",
                                               "evidence": [{"file": "src/app.py", "line": 4,
                                                             "quote": "def parse_config(path):"}]},
                             decision="ask", question="Which function?")
        result, report = self.run_verdict(data)
        self.assertIn("| fail | named wrong `src/app.py:4` |", self.row(report, "References true"))

    def test_no_git_fail_wording(self):
        ctx = context.gather(self.data)  # no repository there
        data = self.findings(check_references={"status": "fail", "summary": "name gone"},
                             decision="ask", question="Which function?")
        result, report = self.run_verdict(data, ctx=ctx)
        row = self.row(report, "References true")
        self.assertIn("| fail (not confirmed) |", row)
        self.assertIn("name gone. Not checked against code (no git repository); it still blocks Ready.", row)

    def test_text_check_fail_without_quote_at_all_level(self):
        cfg = dict(config.DEFAULTS, evidence="all")
        data = self.findings(check_clear={"status": "fail", "summary": "two readings"},
                             decision="ask", question="Which one?")
        result = verdict.evaluate(data, self.ctx, cfg, ticket_text="# t\nStatus:\n\nDo the thing.\n")
        report = verdict.render(result, self.ctx, data)
        row = self.row(report, "Clear")
        self.assertIn("| fail (not confirmed) |", row)
        self.assertIn("two readings. No quote from the ticket was found, so this is the model's claim; it still blocks Ready.", row)


class FoundByName(RepoCase):
    """M2: a file found by its name carries its real first text line, never an empty line 1."""

    def test_found_by_name_gives_first_text_line(self):
        self.init_repo({"src/app.py": "\n\n# leading blank lines\nx = 1\n", "docs/empty.md": ""})
        out = probe.probe(self.project, [{"kind": "path", "value": "app.py", "line": 1}])
        self.assertTrue(out[0]["found"])
        self.assertEqual(out[0]["evidence"], [{"file": "src/app.py", "line": 3, "text": "# leading blank lines"}])
        self.assertEqual(out[0]["note"], "found by name")

    def test_found_by_name_empty_file_has_no_line(self):
        self.init_repo({"src/app.py": "x = 1\n", "docs/empty.md": ""})
        out = probe.probe(self.project, [{"kind": "path", "value": "empty.md", "line": 1}])
        self.assertTrue(out[0]["found"])
        self.assertEqual(out[0]["evidence"], [{"file": "docs/empty.md", "line": None, "text": ""}])
        self.assertEqual(out[0]["note"], "found by name (no text line)")

    def test_found_by_full_path_skips_blank_first_line(self):
        self.init_repo({"src/app.py": "\n\nimport os\n"})
        out = probe.probe(self.project, [{"kind": "path", "value": "src/app.py", "line": 1}])
        self.assertEqual(out[0]["evidence"], [{"file": "src/app.py", "line": 3, "text": "import os"}])

    def test_found_by_name_private_key_not_shown(self):
        key = "-----BEGIN " + "PRIVATE KEY-----\nMIIabc\n-----END " + "PRIVATE KEY-----\n"
        self.init_repo({"keys/id.pem": key, "src/app.py": "x = 1\n"})
        out = probe.probe(self.project, [{"kind": "path", "value": "id.pem", "line": 1}])
        self.assertTrue(out[0]["found"])
        self.assertEqual(out[0]["evidence"], [{"file": "keys/id.pem", "line": None, "text": ""}])
        self.assertNotIn("PRIVATE", json.dumps(out))

    def test_prepare_never_prints_empty_line_one(self):
        self.init_repo({"src/app.py": "\nimport os\n"})
        ticket = self.ticket("# Fix app.py\nStatus:\n\nThe bug is in app.py.\n")
        out = json.loads(self.check("prepare", "--ticket", ticket))
        hits = [e for r in out["references"] for e in r.get("evidence", [])]
        self.assertTrue(hits)
        for e in hits:
            self.assertFalse(e["line"] == 1 and e["text"] == "", e)


class HistoryLead(RepoCase):
    """M3: a symbol that is gone gets a lead to the commit that last added or removed it."""

    def rename_repo(self):
        self.init_repo({"src/app.py": "def load_config(path):\n    return {}\n"})
        self.write("src/app.py", "def parse_config(path):\n    return {}\n")
        self.git("commit", "-q", "-am", "Rename load_config to parse_config")

    def test_renamed_symbol_gets_history_lead(self):
        self.rename_repo()
        out = probe.probe(self.project, [{"kind": "symbol", "value": "load_config", "line": 1}])
        self.assertFalse(out[0]["found"])
        lead = out[0]["history"]
        self.assertEqual(lead["subject"], "Rename load_config to parse_config")
        self.assertRegex(lead["commit"], r"^[0-9a-f]{7,}$")
        self.assertRegex(lead["date"], r"^\d{4}-\d{2}-\d{2}$")
        self.assertIn("a lead, not evidence", lead["hint"])
        self.assertEqual(out[0]["evidence"], [])

    def test_found_symbol_has_no_lead(self):
        self.rename_repo()
        out = probe.probe(self.project, [{"kind": "symbol", "value": "parse_config", "line": 1}])
        self.assertTrue(out[0]["found"])
        self.assertNotIn("history", out[0])

    def test_never_existed_has_no_lead(self):
        self.rename_repo()
        out = probe.probe(self.project, [{"kind": "symbol", "value": "made_up_name", "line": 1}])
        self.assertNotIn("history", out[0])

    def test_short_names_and_strings_skipped(self):
        self.init_repo({"src/app.py": "def abc():\n    return 'old text here'\n"})
        self.write("src/app.py", "def xyz():\n    return 1\n")
        self.git("commit", "-q", "-am", "drop")
        out = probe.probe(self.project, [{"kind": "symbol", "value": "abc", "line": 1},
                                         {"kind": "string", "value": "old text here", "line": 1}])
        for item in out:
            self.assertNotIn("history", item)

    def test_at_most_five_lookups(self):
        names = ["gone_name_%d" % i for i in range(7)]
        self.init_repo({"src/app.py": "".join("def %s():\n    pass\n" % n for n in names)})
        self.write("src/app.py", "x = 1\n")
        self.git("commit", "-q", "-am", "remove all")
        out = probe.probe(self.project, [{"kind": "symbol", "value": n, "line": 1} for n in names])
        self.assertEqual(sum(1 for item in out if "history" in item), 5)

    def test_subject_masked_and_cut(self):
        token = "gh" + "p_" + "Q7w9ErT2yU4iO6pA8sD1fG3hJ5kL0zXabcde"
        self.init_repo({"src/app.py": "def load_config(path):\n    return {}\n"})
        self.write("src/app.py", "x = 1\n")
        self.git("commit", "-q", "-am", "Remove load_config " + token + " " + "y" * 300)
        out = probe.probe(self.project, [{"kind": "symbol", "value": "load_config", "line": 1}])
        subject = out[0]["history"]["subject"]
        self.assertNotIn(token, subject)
        self.assertLessEqual(len(subject), 120)

    def test_option_like_name_is_not_an_option(self):
        # The name is glued to -S, so git never reads it as another option; the lookup just finds nothing.
        self.init_repo({"src/app.py": "x = 1\n"})
        out = probe.probe(self.project, [{"kind": "symbol", "value": "--output=" + os.path.join(self.data, "x"),
                                          "line": 1}])
        self.assertFalse(os.path.exists(os.path.join(self.data, "x")))
        self.assertNotIn("history", out[0])


class Version(RepoCase):
    """M4: the version is 0.2.0 everywhere and the manifest declares the Claude Code floor."""

    def test_versions_agree(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(root, "plugins", "leadsman", ".claude-plugin", "plugin.json")) as fh:
            manifest = json.load(fh)
        self.assertEqual(manifest["version"], "0.2.0")
        self.assertEqual(manifest["engines"], {"claude-code": ">=2.1.271"})
        self.assertIn("0.2.0", self.check("version"))
        with open(os.path.join(root, "CHANGELOG.md")) as fh:
            log = fh.read()
        self.assertIn("## 0.2.0", log)
        self.assertNotIn("unreleased", log.lower())
        with open(os.path.join(root, "README.md")) as fh:
            self.assertIn("2.1.271", fh.read())


if __name__ == "__main__":
    unittest.main()


class FixRound1(RepoCase):
    """QA round 1 (L-1 to L-7): binary and big files, history excludes, timeouts, the cap, note punctuation."""

    def rename_repo(self, extra=None):
        files = {"src/app.py": "def load_config(path):\n    return {}\n"}
        files.update(extra or {})
        self.init_repo(files)
        self.write("src/app.py", "def parse_config(path):\n    return {}\n")
        self.git("commit", "-q", "-am", "Rename load_config to parse_config")

    def path_ref(self, value):
        return {"kind": "path", "value": value, "line": 1}

    def sym_ref(self, value):
        return {"kind": "symbol", "value": value, "line": 1}

    def test_binary_file_found_by_name_shows_no_bytes(self):
        self.init_repo({"src/app.py": "x = 1\n"})
        path = os.path.join(self.project, "sub", "fixture.json")
        os.makedirs(os.path.dirname(path))
        with open(path, "wb") as fh:
            fh.write(b"\x00\x01\x1b[2J\x07garbage\xff\xfe\n")
        self.git("add", "sub/fixture.json")
        self.git("commit", "-q", "-m", "bin")
        out = probe.probe(self.project, [self.path_ref("fixture.json")])
        self.assertEqual(out[0]["evidence"], [{"file": "sub/fixture.json", "line": None, "text": ""}])
        self.assertEqual(out[0]["note"], "found by name (binary file, no text line)")

    def test_big_text_file_by_full_path_gives_its_first_line(self):
        self.init_repo({"big.txt": "hello world line\n" * 200000})
        out = probe.probe(self.project, [self.path_ref("big.txt")])
        self.assertEqual(out[0]["evidence"][0]["line"], 1)
        self.assertEqual(out[0]["evidence"][0]["text"], "hello world line")

    def test_big_text_file_found_by_name_gives_its_first_line(self):
        self.init_repo({"sub/big.txt": "hello world line\n" * 200000})
        out = probe.probe(self.project, [self.path_ref("big.txt")])
        self.assertEqual(out[0]["evidence"][0]["line"], 1)
        self.assertEqual(out[0]["note"], "found by name")

    def test_history_lead_honours_exclude_paths(self):
        self.init_repo({"src/app.py": "x = 1\n"})
        self.write("vendor/lib.py", "def fetch_widgets():\n    pass\n")
        self.git("add", "vendor/lib.py")
        self.git("commit", "-q", "-m", "vendor: bump lib")
        self.write("vendor/lib.py", "x = 2\n")
        self.git("commit", "-q", "-am", "vendor: drop fetch_widgets")
        out = probe.probe(self.project, [self.sym_ref("fetch_widgets")], exclude=["vendor/**"])
        self.assertFalse(out[0]["found"])
        self.assertNotIn("history", out[0])
        out = probe.probe(self.project, [self.sym_ref("fetch_widgets")])
        self.assertIn("history", out[0])

    def test_timed_out_lookup_says_so(self):
        self.rename_repo()
        saved = probe.HISTORY_TIMEOUT
        probe.HISTORY_TIMEOUT = 0.000001  # stands in for a history too long to search in time
        try:
            out = probe.probe(self.project, [self.sym_ref("load_config")])
        finally:
            probe.HISTORY_TIMEOUT = saved
        self.assertNotIn("history", out[0])
        self.assertIn("did not finish in time", out[0]["note"])

    def test_code_like_names_get_the_cap_first(self):
        self.rename_repo()
        refs = [self.sym_ref(v) for v in ("JavaScript", "GitHub", "PostgreSQL", "TypeScript", "WebSocket",
                                          "load_config")]
        out = probe.probe(self.project, refs)
        self.assertIn("history", out[-1], out[-1])
        self.assertIn("no history lookup (at most 5 per ticket)", out[-2]["note"])

    def test_doctor_sample_skips_history(self):
        self.rename_repo()
        calls = []
        saved = probe.probe_history
        probe.probe_history = lambda *a, **k: calls.append(a) or (None, "")
        try:
            probe.probe(self.project, [self.sym_ref("load_config")], history=False)
        finally:
            probe.probe_history = saved
        self.assertEqual(calls, [])

    def unconfirmed_row(self, summary):
        data = self.findings(check_valid={"status": "fail", "summary": summary}, decision="ask", question="Is it?")
        ctx = context.gather(self.project)
        report = verdict.render(verdict.evaluate(data, ctx, dict(config.DEFAULTS)), ctx, data)
        return next(line for line in report.splitlines() if line.startswith("| Still valid |"))

    def test_note_keeps_the_summary_end_mark(self):
        self.init_repo()
        self.assertIn("Is the handler gone? No file:line", self.unconfirmed_row("Is the handler gone?"))
        self.assertIn("Broken! No file:line", self.unconfirmed_row("Broken!"))
        self.assertIn("Handler is gone. No file:line", self.unconfirmed_row("Handler is gone. "))
        self.assertIn("gone... No file:line", self.unconfirmed_row("Handler is gone..."))
        self.assertIn("no handler. No file:line", self.unconfirmed_row("no handler"))
