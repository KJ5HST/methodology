#!/usr/bin/env python3
"""Tests for starter-kit/close_out_report.py -- the Phase 3G report generator and lint.

Not distributed to adopters (it reads this repository's own ledger). Imports the starter-kit module
directly, so what is tested is what ships. stdlib unittest.

Every lint rule is observed REFUSING a corrupted report (a rule never seen to fire is a
suggestion), and the property test renders a report for every complete receipt this repository
has ever kept -- the live ledger and every archived shard -- and requires each to lint clean.

The hook's decision table (HookTable, one test per row) is driven with the payload shape measured
from the real harness (claude 2.1.288). HookMutants then copies the tool, breaks one decision at a
time, and requires the named row to go red -- a row that cannot fail proves nothing.
"""
import glob
import importlib.machinery
import importlib.util
import io
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True  # keep starter-kit/ free of __pycache__

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
TOOL = os.path.join(REPO, "starter-kit", "close_out_report.py")


def load(path, name="close_out_report"):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


cor = load(TOOL)

LEDGER = """# Handoffs

```handoff
session: S2
date: 2026-10-03
status: {status}
self_score: 8
predecessor_score: 7
active_task: demo
runtime_smoke: n/a; quality_ratchet: 11/11 pass · 0 fail · 0 unmeasured · results abc
```

```handoff
session: S1
date: 2026-10-02
status: complete
self_score: 7
predecessor_score: 8
active_task: x
```
"""
TEXTS = dict(deliverable="demo", outcome="done", well="a", badly="b", predecessor="c", nxt="d")


def sh(*a, cwd):
    return subprocess.run(a, cwd=cwd, capture_output=True, text=True, check=True).stdout


def make_repo(status="complete", ledger=None):
    t = tempfile.mkdtemp()
    sh("git", "init", "-q", ".", cwd=t)
    sh("git", "config", "user.email", "t@e.com", cwd=t)
    sh("git", "config", "user.name", "T", cwd=t)
    sh("git", "config", "commit.gpgsign", "false", cwd=t)
    with open(os.path.join(t, "HANDOFFS.md"), "w", encoding="utf-8", newline="") as f:
        f.write(ledger if ledger is not None else LEDGER.format(status=status))
    sh("git", "add", ".", cwd=t)
    sh("git", "commit", "-qm", "c", cwd=t)
    return t


# The file an adopter actually receives: starter-kit/HANDOFFS.md, written once into the project and never
# re-synced, so its documentation example stays in every adopter's ledger for good. LEDGER above is a synthetic
# ledger with no such example; these helpers build ledgers from the real seed.
SEED = os.path.join(REPO, "starter-kit", "HANDOFFS.md")
CHECK_HANDOFF = os.path.join(REPO, "bin", "check-handoff")


def seed_text():
    with open(SEED, encoding="utf-8") as f:
        return f.read()


def receipt(session, date="2026-11-05", status="complete", self_score="8", predecessor="7"):
    """One ```handoff block as an adopter writes it. predecessor=None leaves the key out, as the seed tells Session 1."""
    keys = [("session", session), ("date", date), ("status", status), ("self_score", self_score),
            ("predecessor_score", predecessor), ("active_task", "demo"), ("runtime_smoke", "n/a — docs-only")]
    return "```handoff\n" + "".join(f"{k}: {v}\n" for k, v in keys if v is not None) + "```\n"


def ledger_with(*receipts, seed=True):
    """The shipped seed (or a bare heading) with `receipts` below it, newest first, as an adopter's ledger reads."""
    return (seed_text().rstrip("\n") + "\n\n" if seed else "# Handoffs\n\n") + "\n".join(receipts)


def run_cli(*args, cwd, stdin=None):
    return subprocess.run([sys.executable, TOOL, *args], cwd=cwd, input=stdin, capture_output=True, text=True)


class Parse(unittest.TestCase):
    def test_receipts_in_order_first_line_value(self):
        r = cor.parse_receipts(LEDGER.format(status="complete"))
        self.assertEqual([x["session"] for x in r], ["S2", "S1"])
        self.assertEqual(r[0]["self_score"], "8")

    def test_prose_mentioning_the_fence_is_not_a_receipt(self):
        s = "run `grep -c '^```handoff' HANDOFFS.md`\n" + LEDGER.format(status="complete")
        self.assertEqual(len(cor.parse_receipts(s)), 2)

    def test_gate_citation_and_default(self):
        r = cor.parse_receipts(LEDGER.format(status="complete"))
        self.assertEqual(cor.facts(r[0], r[1], "h", 0)["gate"], "11/11 pass · 0 fail · 0 unmeasured")
        self.assertEqual(cor.facts(r[1], {}, "h", 0)["gate"], "not cited")

    def sessions(self, text):
        return [x.get("session") for x in cor.parse_receipts(text)]

    def test_a_documentation_example_in_a_four_backtick_wrapper_is_not_a_receipt(self):
        example = "````\n```handoff\nsession: S<N>\nstatus: <pending | complete>\n```\n````\n\n"
        self.assertEqual(self.sessions("# H\n\n" + example + receipt("S1", predecessor=None)), ["S1"])

    def test_the_shipped_seed_holds_no_receipt_and_a_receipt_under_it_is_the_only_one(self):
        self.assertEqual(self.sessions(seed_text()), [])
        self.assertEqual(self.sessions(ledger_with(receipt("S2"), receipt("S1"))), ["S2", "S1"])

    def test_a_handoff_block_inside_any_other_fence_is_not_a_receipt(self):
        inner = "```handoff\nsession: S9\nstatus: complete\n"
        for name, text in (("a bare three-backtick fence", "```\n" + inner + "```\n"),
                           ("a tagged fence", "```sh\n" + inner + "```\n"),
                           ("a five-backtick wrapper", "`````\n" + inner + "```\n`````\n")):
            with self.subTest(name):
                self.assertEqual(self.sessions(text + "\n" + receipt("S1", predecessor=None)), ["S1"])

    def test_windows_line_endings_and_a_trailing_blank_on_the_opener_still_parse(self):
        text = "```handoff \r\nsession: S1\r\ndate: 2026-11-05\r\n```\r\n"
        self.assertEqual(cor.parse_receipts(text), [{"session": "S1", "date": "2026-11-05"}])

    def test_a_first_session_is_s1_without_a_predecessor_score_and_nothing_else(self):
        for r, want in (({"session": "S1"}, True), ({"session": "S1", "predecessor_score": " "}, True),
                        ({"session": "S1", "predecessor_score": "8"}, False), ({"session": "S1", "predecessor_score": "soon"}, False),
                        ({"session": "S2"}, False), ({"session": "S1-ratchet"}, False), ({}, False)):
            with self.subTest(r):
                self.assertIs(cor.is_first_session(r), want)


class Render(unittest.TestCase):
    def setUp(self):
        self.repo = make_repo()
        self.addCleanup(lambda: __import__("shutil").rmtree(self.repo))
        self.m = cor.live_facts(os.path.join(self.repo, "HANDOFFS.md"), self.repo)

    def good(self):
        return cor.render(self.m, *TEXTS.values())

    def test_output_lints_clean_and_has_the_shape(self):
        t = self.good()
        self.assertEqual(cor.lint(t, self.m), [])
        self.assertTrue(t.startswith("## Close-out report: S2 · 2026-10-03\n"))
        self.assertTrue(t.endswith("\nSession over.\n"))
        self.assertIn("**Predecessor handoff (S1):** 7/10", t)

    def test_head_is_computed_from_git_not_the_receipt(self):
        self.assertEqual(self.m["head"], sh("git", "rev-parse", "--short", "HEAD", cwd=self.repo).strip())

    def test_refuses_each_empty_text(self):
        for i, k in enumerate(cor.FIELDS):
            v = list(TEXTS.values())
            v[i] = " "
            with self.assertRaises(ValueError, msg=k):
                cor.render(self.m, *v)

    def test_refuses_over_long_text_instead_of_truncating(self):
        v = list(TEXTS.values())
        v[2] = "x" * (cor.FIELD_MAX + 1)
        with self.assertRaisesRegex(ValueError, "301 characters"):
            cor.render(self.m, *v)

    def test_accepts_exactly_the_field_cap(self):
        v = list(TEXTS.values())
        v[2] = "x" * cor.FIELD_MAX
        self.assertEqual(cor.lint(cor.render(self.m, *v), self.m), [])

    def test_refuses_pipe_and_newline(self):
        for bad in ("a | b", "a\nb"):
            v = list(TEXTS.values())
            v[4] = bad
            with self.assertRaises(ValueError):
                cor.render(self.m, *v)

    def test_worst_case_fits_the_total_cap(self):
        m = dict(self.m, gate="x" * 60)
        full = ["y" * cor.FIELD_MAX, "y" * cor.OUTCOME_MAX] + ["y" * cor.FIELD_MAX] * 4
        self.assertLessEqual(len(cor.render(m, *full).encode()), cor.TOTAL_MAX)

    def test_refuses_a_paragraph_as_the_outcome(self):
        v = list(TEXTS.values())
        v[1] = "z" * (cor.OUTCOME_MAX + 1)
        with self.assertRaisesRegex(ValueError, "--outcome"):
            cor.render(self.m, *v)


class LintMutants(unittest.TestCase):
    """Ten corruptions of a good report; each must be refused, and by the rule it targets."""

    def setUp(self):
        self.repo = make_repo()
        self.addCleanup(lambda: __import__("shutil").rmtree(self.repo))
        self.m = cor.live_facts(os.path.join(self.repo, "HANDOFFS.md"), self.repo)
        self.good = cor.render(self.m, *TEXTS.values())

    def refused(self, text, rule):
        errs = cor.lint(text, self.m)
        self.assertTrue(any(e.startswith(rule) for e in errs), f"{rule} not raised: {errs}")

    def test_drop_closing_line(self):
        self.refused(self.good.replace("\nSession over.\n", "\n"), "R3")

    def test_text_after_closing_line(self):
        self.refused(self.good + "\nShall I continue?\n", "R3")

    def test_prefix_before_heading(self):
        self.refused("Here is the summary:\n\n" + self.good, "R1")

    def test_heading_names_another_session(self):
        self.refused(self.good.replace("S2 ·", "S9 ·"), "R1")

    def test_wrong_self_score(self):
        self.refused(self.good.replace("8/10", "9/10"), "R4")

    def test_wrong_predecessor_score(self):
        self.refused(self.good.replace("7/10", "6/10"), "R4")

    def test_stale_head(self):
        self.refused(self.good.replace(self.m["head"], "deadbee"), "R5")

    def test_missing_label(self):
        self.refused(self.good.replace("**Next session:**", "Next:"), "R2")

    def test_labels_out_of_order(self):
        t = self.good.replace("**Record:**", "**Zed:**").replace("**Next session:**", "**Record:**")
        self.refused(t.replace("**Zed:**", "**Next session:**"), "R2")

    def test_table_pipe(self):
        self.refused(self.good.replace("DONE", "DONE | x"), "R6")

    def test_over_total_cap(self):
        self.refused(self.good.replace("demo", "x" * 2100, 1), "R7")

    def test_empty_message_is_refused_not_crashed(self):
        self.assertTrue(cor.lint("", self.m))


class Cli(unittest.TestCase):
    def setUp(self):
        self.repo = make_repo()
        self.addCleanup(lambda: __import__("shutil").rmtree(self.repo))
        self.args = ["--deliverable", "demo", "--outcome", "done", "--well", "a", "--badly", "b",
                     "--predecessor", "c", "--next", "d"]

    def test_print_then_check_round_trip(self):
        p = run_cli(*self.args, cwd=self.repo)
        self.assertEqual(p.returncode, 0, p.stderr)
        c = run_cli("--check", "-", cwd=self.repo, stdin=p.stdout)
        self.assertEqual((c.returncode, c.stdout.strip()), (0, "OK"))

    def test_check_refuses_a_hand_written_report(self):
        c = run_cli("--check", "-", cwd=self.repo, stdin="Done. All shipped.\n")
        self.assertEqual(c.returncode, 1)
        self.assertIn("R1", c.stdout)

    def test_report_goes_stale_after_a_commit(self):
        p = run_cli(*self.args, cwd=self.repo)
        with open(os.path.join(self.repo, "n.txt"), "w") as f:
            f.write("x")
        sh("git", "add", ".", cwd=self.repo)
        sh("git", "commit", "-qm", "later", cwd=self.repo)
        c = run_cli("--check", "-", cwd=self.repo, stdin=p.stdout)
        self.assertEqual(c.returncode, 1)
        self.assertIn("R5", c.stdout)

    def test_missing_text_is_refused_with_exit_2(self):
        p = run_cli("--deliverable", "demo", cwd=self.repo)
        self.assertEqual(p.returncode, 2)
        self.assertIn("--outcome is required", p.stderr)

    def test_pending_receipt_is_refused(self):
        r = make_repo("pending")
        self.addCleanup(lambda: __import__("shutil").rmtree(r))
        p = run_cli(*self.args, cwd=r)
        self.assertEqual(p.returncode, 2)
        self.assertIn("not complete", p.stderr)

    def test_missing_ledger_is_refused(self):
        p = run_cli(*self.args, "--ledger", "nope.md", cwd=self.repo)
        self.assertEqual(p.returncode, 2)

    def test_dirty_count_is_reported(self):
        with open(os.path.join(self.repo, "u.txt"), "w") as f:
            f.write("x")
        self.assertIn("1 uncommitted", run_cli(*self.args, cwd=self.repo).stdout)


NEW_RECEIPT = """```handoff
session: S3
date: 2026-10-04
status: {status}
self_score: 6
predecessor_score: 8
active_task: next
runtime_smoke: n/a
```

"""


class HookCase(unittest.TestCase):
    """A repository whose newest receipt is pending, a session id, and the means to fire the hook at it.
    TOOL_PATH is rebound by HookMutants to a broken copy of the tool."""

    TOOL_PATH = TOOL

    def setUp(self):
        self.repo = make_repo("pending")
        self.addCleanup(shutil.rmtree, self.repo, ignore_errors=True)
        self.mod = load(self.TOOL_PATH, "hook_under_test")
        self.sid = "sess-1"
        self.gitdir = os.path.join(self.repo, ".git")

    def payload(self, event, msg="", active=False, sid=None, cwd=None, source="startup"):
        p = {"session_id": sid or self.sid, "transcript_path": "/x", "cwd": cwd or self.repo, "hook_event_name": event}
        if event == "SessionStart":
            p["source"] = source
        else:  # the Stop payload as the real harness sent it; msg=None leaves the message out entirely
            p.update({"prompt_id": "p", "permission_mode": "default", "stop_hook_active": active,
                      "background_tasks": [], "session_crons": []})
            if msg is not None:
                p["last_assistant_message"] = msg
        return p

    def start(self, **kw):
        return self.mod.decide(self.payload("SessionStart", **kw))

    def stop(self, msg="", **kw):
        return self.mod.decide(self.payload("Stop", msg, **kw))

    def hook_cli(self, payload):
        return subprocess.run([sys.executable, self.TOOL_PATH, "--hook"], cwd=self.repo, capture_output=True,
                              text=True, input=payload if isinstance(payload, str) else json.dumps(payload))

    def write_ledger(self, text, msg="ledger"):
        with open(os.path.join(self.repo, "HANDOFFS.md"), "w", encoding="utf-8") as f:
            f.write(text)
        sh("git", "add", ".", cwd=self.repo)
        sh("git", "commit", "-qm", msg, cwd=self.repo)

    def close_out(self):  # the session completes its receipt and commits it
        self.write_ledger(LEDGER.format(status="complete"), "close-out")

    def commit(self, name="n.txt"):
        with open(os.path.join(self.repo, name), "w") as f:
            f.write("x")
        sh("git", "add", ".", cwd=self.repo)
        sh("git", "commit", "-qm", name, cwd=self.repo)

    def report(self):
        m = self.mod.live_facts(os.path.join(self.repo, "HANDOFFS.md"), self.repo)
        return self.mod.render(m, *TEXTS.values())

    def log(self):
        p = os.path.join(self.gitdir, "close-out-report.log")
        if not os.path.exists(p):
            return ""
        with open(p, encoding="utf-8") as f:
            return f.read()

    def assertBlocked(self, r):
        self.assertIsNotNone(r, "expected a block, got allow")
        self.assertEqual(r["decision"], "block")


class HookTable(HookCase):
    """The hook's decision table, one test per row (rows 1-10 are the core cases; 11 onward were added later)."""

    def test_row01_receipt_still_pending_allows(self):
        self.start()
        self.assertIsNone(self.stop("hello"))

    def test_row02_closed_out_but_not_reported_blocks(self):
        self.start()
        self.close_out()
        r = self.stop("Done.")
        self.assertBlocked(r)
        self.assertIn("close_out_report.py", r["reason"])  # it names the command to run
        self.assertIn("--deliverable", r["reason"])
        self.assertIn("R1", r["reason"])                   # and what was wrong
        self.assertIn("sess-1 blocked R1,R2", self.log())  # one trace line per block

    def test_row03_the_harness_forced_retry_allows(self):
        self.start()
        self.close_out()
        self.assertIsNone(self.stop("Done.", active=True))
        self.assertIn("retry-unclean R1", self.log())
        self.assertNotIn("blocked", self.log())

    def test_row04_a_clean_report_allows_and_is_stamped(self):
        self.start()
        self.close_out()
        self.assertIsNone(self.stop(self.report()))
        self.assertEqual(len(glob_(self.gitdir, "close-out-stamp-*")), 1)
        self.assertIn("reported", self.log())

    def test_row05_later_chat_after_the_report_allows(self):
        self.start()
        self.close_out()
        self.stop(self.report())
        self.assertIsNone(self.stop("Sure, anything else?"))

    def test_row06_a_commit_after_the_report_blocks(self):
        self.start()
        self.close_out()
        self.stop(self.report())
        self.commit()  # an action after the report changes the state the report described
        self.assertBlocked(self.stop("Pushed."))

    def test_row07_resume_keeps_the_baseline(self):
        self.start()
        self.close_out()
        self.start(source="resume")
        self.assertBlocked(self.stop("x"))

    def test_row08_a_stale_report_is_not_accepted(self):
        self.start()
        self.close_out()
        old = self.report()
        self.stop(old)
        self.commit()
        r = self.stop(old)
        self.assertBlocked(r)
        self.assertIn("R5", r["reason"])

    def test_row09_no_baseline_allows(self):
        self.close_out()  # the hook was installed after this session began
        self.assertIsNone(self.stop("Done."))

    def test_row10_an_internal_error_exits_zero_silently(self):
        self.start()
        self.close_out()
        (baseline,) = glob_(self.gitdir, "close-out-baseline-*")
        with open(baseline, "w", encoding="utf-8") as f:
            f.write("{not json")  # the hook's own state file is garbled: json.load raises inside decide()
        p = self.hook_cli(self.payload("Stop", "Done."))
        self.assertEqual((p.returncode, p.stdout), (0, ""))

    def test_row11_a_payload_without_the_message_allows(self):
        self.start()
        self.close_out()
        self.assertIsNone(self.stop(None))

    def test_row12_a_session_started_in_a_subdirectory_still_blocks(self):
        sub = os.path.join(self.repo, "sub")
        os.mkdir(sub)
        self.mod.decide(self.payload("SessionStart", cwd=sub))
        self.close_out()
        self.assertBlocked(self.mod.decide(self.payload("Stop", "Done.", cwd=sub)))

    def test_row13_a_repository_without_a_ledger_is_silent(self):
        os.remove(os.path.join(self.repo, "HANDOFFS.md"))
        for ev in ("SessionStart", "Stop"):
            p = self.hook_cli(self.payload(ev, "Done."))
            self.assertEqual((p.returncode, p.stdout), (0, ""), ev)

    def test_row14_state_lives_in_dot_git_never_in_the_tree(self):
        self.start()
        self.close_out()
        self.stop(self.report())
        self.assertEqual(sh("git", "status", "--porcelain", cwd=self.repo), "")
        for pat in ("close-out-baseline-*", "close-out-stamp-*", "close-out-report.log"):
            self.assertEqual(len(glob_(self.gitdir, pat)), 1, pat)

    def test_row15_a_session_id_with_slashes_is_a_file_name_not_a_path(self):
        sid = "a/../../b"
        self.mod.decide(self.payload("SessionStart", sid=sid))
        self.close_out()
        self.assertBlocked(self.mod.decide(self.payload("Stop", "Done.", sid=sid)))
        self.assertTrue(os.path.exists(os.path.join(self.gitdir, "close-out-baseline-a_.._.._b")))

    def test_row16_a_receipt_claimed_and_completed_in_the_session_is_owed(self):
        done = LEDGER.format(status="complete")
        self.write_ledger(done)  # the session begins with S2 complete...
        self.start()
        claimed = done.replace("# Handoffs\n\n", "# Handoffs\n\n" + NEW_RECEIPT.format(status="pending"), 1)
        self.write_ledger(claimed, "claim")
        self.assertIsNone(self.stop("working"))
        self.write_ledger(claimed.replace("status: pending", "status: complete"), "close-out")  # ...and closes out S3
        self.assertBlocked(self.stop("Done."))

    def test_row17_a_session_that_began_complete_owes_nothing(self):
        self.close_out()
        self.start()
        self.assertIsNone(self.stop("Done."))

    def test_row18_the_reasons_command_runs_from_anywhere_and_its_output_is_accepted(self):
        self.start()
        self.close_out()
        r = self.stop("Done.")
        cmd = re.search(r"Run: (.*?) --deliverable", r["reason"]).group(1)
        elsewhere = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, elsewhere, ignore_errors=True)
        argv = shlex.split(cmd) + ["--deliverable", "demo", "--outcome", "done", "--well", "a", "--badly", "b",
                                   "--predecessor", "c", "--next", "d"]
        p = subprocess.run(argv, cwd=elsewhere, capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIsNone(self.stop(p.stdout, active=True))
        self.assertIn("reported", self.log())

    # Rows 19 to 21: the ledger an adopter really has, which starts from the shipped seed. Its documentation
    # example once read as the newest receipt, and the hook allowed every Stop without a word.
    def test_row19_the_shipped_seed_does_not_hide_a_closed_out_receipt(self):
        self.write_ledger(ledger_with(receipt("S3", status="pending"), receipt("S2")))
        self.start()
        self.write_ledger(ledger_with(receipt("S3"), receipt("S2")), "close-out")
        r = self.stop("All done!")
        self.assertBlocked(r)
        self.assertIn("sess-1 blocked R1,R2", self.log())
        self.assertIsNone(self.stop(self.report()))  # and the report it asks for is accepted

    def test_row20_session_one_on_a_fresh_seed_is_held_to_the_report(self):
        self.write_ledger(seed_text())  # not a single receipt yet: the hook must neither raise nor go inert
        self.assertIsNone(self.start())
        self.write_ledger(ledger_with(receipt("S1", status="pending", predecessor=None)), "claim")
        self.assertIsNone(self.stop("working"))
        self.write_ledger(ledger_with(receipt("S1", predecessor=None)), "close-out")
        self.assertBlocked(self.stop("All done!"))
        self.assertIsNone(self.stop(self.report()))  # the first-session report lints clean against its own receipt

    def test_row21_a_ledger_with_no_receipt_allows_quietly(self):
        # "not a ledger" is what row 10 used to raise on (the first receipt was read by index); it is no error now
        for name, text in (("the seed with no receipt", seed_text()), ("text with no fence at all", "not a ledger\n")):
            with self.subTest(name):
                self.write_ledger(text)
                self.assertIsNone(self.start(sid="a"))
                self.assertIsNone(self.stop("hello", sid="a"))
                for event in ("SessionStart", "Stop"):
                    p = self.hook_cli(self.payload(event, "hello", sid="b"))
                    self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "", ""))


def glob_(d, pat):
    return glob.glob(os.path.join(d, pat))


class HookCli(HookCase):
    """The --hook flag as the harness calls it: a payload on stdin, JSON on stdout only to block, exit 0."""

    def test_a_block_is_printed_as_json_and_exits_zero(self):
        self.hook_cli(self.payload("SessionStart"))
        self.close_out()
        p = self.hook_cli(self.payload("Stop", "Done."))
        self.assertEqual(p.returncode, 0, p.stderr)
        out = json.loads(p.stdout)
        self.assertEqual(out["decision"], "block")
        self.assertIn("reason", out)

    def test_an_allow_prints_nothing(self):
        p = self.hook_cli(self.payload("SessionStart"))
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "", ""))

    def test_garbage_or_empty_stdin_exits_zero_silently(self):
        for junk in ("not json", ""):
            p = self.hook_cli(junk)
            self.assertEqual((p.returncode, p.stdout), (0, ""), repr(junk))

    def test_hook_mode_runs_before_the_pending_refusal_that_render_mode_makes(self):
        self.assertEqual(run_cli(*[x for k in ("deliverable", "outcome", "well", "badly", "predecessor", "next")
                                   for x in ("--" + k, "x")], cwd=self.repo).returncode, 2)  # render refuses
        self.assertEqual(self.hook_cli(self.payload("Stop", "hello")).returncode, 0)  # the hook never does


# What is broken, the edits that break it (each anchor must occur exactly once), the row that must go red.
HOOK_MUTANTS = [
    ("the forced-retry guard is dropped", [('if payload.get("stop_hook_active"):', "if False:")],
     "test_row03_the_harness_forced_retry_allows"),
    ("the already-reported stamp check is dropped", [("if json.load(f) == state:", "if False:")],
     "test_row05_later_chat_after_the_report_allows"),
    ("SessionStart overwrites the baseline", [('with open(base, "x", encoding="utf-8")', 'with open(base, "w", encoding="utf-8")')],
     "test_row07_resume_keeps_the_baseline"),
    ("a missing baseline counts as owed",
     [('if not os.path.exists(base) or "last_assistant_message" not in payload:',
       'if "last_assistant_message" not in payload:'),
      ('with open(base, encoding="utf-8") as f:\n        began = json.load(f)',
       'began = ["?", "?", "?"]')],
     "test_row09_no_baseline_allows"),
    ("an internal error exits 2", [("            out = None\n        if out:", "            return 2\n        if out:")],
     "test_row10_an_internal_error_exits_zero_silently"),
    ("the stamp ignores HEAD", [('state = [m["head"], ', 'state = ["x", ')],
     "test_row06_a_commit_after_the_report_blocks"),
    ("a missing message is read as empty",
     [('if not os.path.exists(base) or "last_assistant_message" not in payload:', "if not os.path.exists(base):"),
      ('lint(payload["last_assistant_message"], m)', 'lint(payload.get("last_assistant_message", ""), m)')],
     "test_row11_a_payload_without_the_message_allows"),
    ("the session id is used as a path", [("[:100]", "[:100] if 0 else str(sid)")],
     "test_row15_a_session_id_with_slashes_is_a_file_name_not_a_path"),
    ("the ledger is looked for in the payload's cwd, not the repository root",
     [('ledger, _found = resolve_ledger(top)', 'ledger, _found = resolve_ledger(cwd)')],
     "test_row12_a_session_started_in_a_subdirectory_still_blocks"),
    ("a receipt that began pending is not owed", [('and began[2] == "complete"', "")],
     "test_row02_closed_out_but_not_reported_blocks"),
    ("a receipt claimed in the session is not owed", [('(began[:2] == _ident(newest)[:2] and began[2] == "complete")', '(began[2] == "complete")')],
     "test_row16_a_receipt_claimed_and_completed_in_the_session_is_owed"),
    ("a block leaves no log line", [('_log(gitdir, sid, f"blocked {codes}")', "pass")],
     "test_row02_closed_out_but_not_reported_blocks"),
    ("an unclean retry leaves no log line", [('_log(gitdir, sid, f"retry-unclean {codes}")', "pass")],
     "test_row03_the_harness_forced_retry_allows"),
    ("an accepted report leaves no log line", [('_log(gitdir, sid, "reported")', "pass")],
     "test_row04_a_clean_report_allows_and_is_stamped"),
    ("the command in the reason names no ledger or repository",
     [('"--ledger", shlex.quote(ledger),\n                    "--cwd", shlex.quote(top)]', "]")],
     "test_row18_the_reasons_command_runs_from_anywhere_and_its_output_is_accepted"),
    ("the seed's documentation example is read as a receipt again",
     [('if fence and fence.group(2).split()[:1] != ["handoff"]:', "if False:")],
     "test_row19_the_shipped_seed_does_not_hide_a_closed_out_receipt"),
    ("Session 1 is held to a predecessor score",
     [('if k == "predecessor_score" and is_first_session(r[0]):', "if False:")],
     "test_row20_session_one_on_a_fresh_seed_is_held_to_the_report"),
    ("a ledger with no receipt is read by index", [("newest = receipts[0] if receipts else {}", "newest = receipts[0]")],
     "test_row21_a_ledger_with_no_receipt_allows_quietly"),
]


def _run_row(tool_path, row):
    cls = type("Row", (HookTable,), {"TOOL_PATH": tool_path})
    return unittest.TextTestRunner(stream=io.StringIO(), verbosity=0).run(unittest.TestSuite([cls(row)]))


class HookMutants(unittest.TestCase):
    """One decision broken at a time in a copy of the tool; the named row must go red, and the same row must
    be green on an unbroken copy at the same path, so a red row is the mutation's doing and not the copy's."""

    @staticmethod
    def make(name, edits, row):
        def test(self):
            with open(TOOL, encoding="utf-8") as f:
                src = f.read()
            d = tempfile.mkdtemp()
            self.addCleanup(shutil.rmtree, d, ignore_errors=True)
            copies = {}
            for kind in ("control", "mutant"):  # the real file name, in its own directory: rows name it
                os.mkdir(os.path.join(d, kind))
                copies[kind] = os.path.join(d, kind, "close_out_report.py")
            control, mutant = copies["control"], copies["mutant"]
            with open(control, "w", encoding="utf-8") as f:
                f.write(src)
            for old, new in edits:
                self.assertEqual(src.count(old), 1, f"mutation anchor must occur exactly once: {old!r}")
                src = src.replace(old, new)
            with open(mutant, "w", encoding="utf-8") as f:
                f.write(src)
            load(mutant, "mutant")  # a file that no longer imports is not a mutant, it is a typo
            self.assertTrue(_run_row(control, row).wasSuccessful(), f"{row} is red on an UNBROKEN copy")
            self.assertFalse(_run_row(mutant, row).wasSuccessful(), f"{row} stayed green with: {name}")
        return test


for _i, (_name, _edits, _row) in enumerate(HOOK_MUTANTS, 1):
    setattr(HookMutants, f"test_mutant{_i:02d}_{re.sub(r'[^a-z0-9]+', '_', _name.lower())[:48]}",
            HookMutants.make(_name, _edits, _row))


class Property(unittest.TestCase):
    """A report for every complete receipt the repository has ever kept lints clean."""

    def receipts(self):
        paths = [os.path.join(REPO, "HANDOFFS.md")]
        paths += sorted(p for p in glob.glob(os.path.join(REPO, "docs", "archive", "HANDOFFS*.md")))
        out = []
        for p in paths:
            with open(p, encoding="utf-8") as f:
                rs = cor.parse_receipts(f.read())
            # within one file, newest first; the predecessor is the next block
            out += [(os.path.basename(p), r, rs[i + 1] if i + 1 < len(rs) else {}) for i, r in enumerate(rs)]
        return [x for x in out if x[1].get("status") == "complete"]

    def test_every_complete_receipt_renders_and_lints_clean(self):
        rs = self.receipts()
        self.assertGreaterEqual(len(rs), 30, "the ledger and its archives should hold at least thirty complete receipts")
        bad, unscored = [], []
        for fname, r, prev in rs:
            if not (r.get("self_score", "").isdigit()
                    and (r.get("predecessor_score", "").isdigit() or cor.is_first_session(r))):
                unscored.append((fname, r.get("session"), r.get("date")))
                continue
            m = cor.facts(r, prev, "abc1234", 0)
            try:
                text = cor.render(m, "d", "done", "w", "b", "p", "n")
            except ValueError as e:
                bad.append(f"{fname} {r.get('session')} {r.get('date')}: {e}")
                continue
            errs = cor.lint(text, m)
            if errs:
                bad.append(f"{fname} {r.get('session')} {r.get('date')}: {errs}")
        self.assertEqual(bad, [], "\n".join(bad[:10]))
        # The first receipt ever written (S1, 2026-07-08) predates predecessor_score. It used to be the one
        # pinned exception; a Session 1 has no predecessor to score, so it now renders as a first session like
        # any adopter's. Any unscored receipt means the ledger stopped recording scores.
        self.assertEqual(unscored, [])
        first = [(r.get("session"), r.get("date")) for _fname, r, _prev in rs if cor.is_first_session(r)]
        self.assertEqual(first, [("S1", "2026-07-08")])  # by receipt, not by the file a trim may have moved it to


class TheShippedSeed(unittest.TestCase):
    """The tool run on the ledger an adopter really has: the shipped seed with receipts under it. An adopter hit
    all of this at Phase 3G and could only write the report by hand, because the tool refused. Rows A to D are
    its four ledger shapes: A the control with no seed, B the seed and real receipts, C and D Session 1 without
    and with the seed."""

    ARGS = ["--deliverable", "demo", "--outcome", "done", "--well", "a", "--badly", "b", "--predecessor", "c", "--next", "d"]

    def run_on(self, text, *extra):
        r = make_repo(ledger=text)
        self.addCleanup(shutil.rmtree, r, ignore_errors=True)
        return r, run_cli(*self.ARGS, *extra, cwd=r)

    def assertPrintsAndLints(self, r, p):
        self.assertEqual((p.returncode, p.stderr), (0, ""))
        c = run_cli("--check", "-", cwd=r, stdin=p.stdout)
        self.assertEqual((c.returncode, c.stdout.strip()), (0, "OK"))

    def test_row_a_without_the_seed_prints_the_report(self):  # the control: no documentation example
        r, p = self.run_on(ledger_with(receipt("S3"), receipt("S2"), seed=False))
        self.assertPrintsAndLints(r, p)
        self.assertTrue(p.stdout.startswith("## Close-out report: S3 · 2026-11-05\n"))
        self.assertIn("**Predecessor handoff (S2):** 7/10", p.stdout)

    def test_row_b_the_seed_and_real_receipts_print_the_report(self):
        r, p = self.run_on(ledger_with(receipt("S3"), receipt("S2")))
        self.assertPrintsAndLints(r, p)
        self.assertTrue(p.stdout.startswith("## Close-out report: S3 · 2026-11-05\n"))
        self.assertIn("**Predecessor handoff (S2):** 7/10", p.stdout)

    def test_rows_c_and_d_session_one_with_no_predecessor_score_prints_the_report(self):
        for seed in (False, True):
            with self.subTest(seed=seed):
                r, p = self.run_on(ledger_with(receipt("S1", predecessor=None), seed=seed))
                self.assertPrintsAndLints(r, p)
                self.assertTrue(p.stdout.startswith("## Close-out report: S1 · 2026-11-05\n"))
                self.assertIn("**Predecessor handoff (none):** n/a, first session — c", p.stdout)
                self.assertIn("**Self-assessment:** 8/10", p.stdout)

    def test_a_first_session_report_that_scores_a_predecessor_is_refused_by_lint(self):
        r, p = self.run_on(ledger_with(receipt("S1", predecessor=None)))
        c = run_cli("--check", "-", cwd=r, stdin=p.stdout.replace("n/a, first session", "7/10"))
        self.assertEqual(c.returncode, 1)
        self.assertIn("R4", c.stdout)

    def test_the_seed_alone_is_refused_for_having_no_receipt_not_for_its_example(self):
        _r, p = self.run_on(seed_text())
        self.assertEqual(p.returncode, 2)
        self.assertIn("no handoff receipt", p.stderr)
        self.assertNotIn("S<N>", p.stderr)

    def test_a_pending_newest_receipt_is_still_refused_on_the_seed(self):
        _r, p = self.run_on(ledger_with(receipt("S3", status="pending"), receipt("S2")))
        self.assertEqual(p.returncode, 2)
        self.assertIn("newest receipt (S3) is pending", p.stderr)

    def test_only_session_one_is_excused_from_the_predecessor_score(self):
        for name, text in (("S2 with S1 below it", ledger_with(receipt("S2", predecessor=None), receipt("S1", predecessor=None))),
                           ("S2 alone", ledger_with(receipt("S2", predecessor=None))),
                           ("S1 whose score is not a number", ledger_with(receipt("S1", predecessor="soon")))):
            with self.subTest(name):
                _r, p = self.run_on(text)
                self.assertEqual(p.returncode, 2)
                self.assertIn("newest receipt has no numeric predecessor_score", p.stderr)

    def test_a_session_one_receipt_that_does_carry_a_score_still_shows_it(self):
        r, p = self.run_on(ledger_with(receipt("S1", predecessor="8")))
        self.assertPrintsAndLints(r, p)
        self.assertIn("**Predecessor handoff (?):** 8/10", p.stdout)


def load_check_handoff():
    loader = importlib.machinery.SourceFileLoader("check_handoff_under_test", CHECK_HANDOFF)
    spec = importlib.util.spec_from_loader(loader.name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


class ParityWithCheckHandoff(unittest.TestCase):
    """bin/check-handoff and this tool read the same file, so they must find the same receipts. The checker is
    canonical-only and this tool is distributed, so the scanner is written twice and THIS test is what keeps the
    two from drifting: it fails on the first ledger where they disagree about what the receipts are."""

    @classmethod
    def setUpClass(cls):
        cls.ch = load_check_handoff()

    def theirs(self, text):
        return [self.ch.parse_block(b).get("session", "").strip() for b in self.ch.extract_blocks(text)]

    def ours(self, text):
        return [r.get("session", "").strip() for r in cor.parse_receipts(text)]

    def test_both_find_the_same_receipts_in_ledgers_built_to_tell_them_apart(self):
        ex = "````\n```handoff\nsession: S<N>\nstatus: <pending | complete>\n```\n````\n\n"
        inner = "```handoff\nsession: S9\nstatus: complete\n```\n"
        fixtures = {
            "the seed alone": seed_text(),
            "the seed and two receipts": ledger_with(receipt("S3"), receipt("S2")),
            "a bare heading and one receipt": ledger_with(receipt("S1", predecessor=None), seed=False),
            "an example in a four-backtick wrapper": "# H\n\n" + ex + receipt("S2") + "\n" + receipt("S1"),
            "a receipt inside a tagged fence": "```sh\n" + inner + "\n" + receipt("S1"),
            "a receipt inside a five-backtick wrapper": "`````\n" + inner + "`````\n\n" + receipt("S1"),
            "windows line endings": (receipt("S2") + "\n" + receipt("S1")).replace("\n", "\r\n"),
            "a trailing blank on the opener": receipt("S1").replace("```handoff\n", "```handoff \n", 1),
            "a stray bare fence above the receipts": "```\n\n" + receipt("S2") + "\n" + receipt("S1"),
            "a four-backtick closer on a receipt": receipt("S2").replace("\n```\n", "\n````\n") + "\n" + receipt("S1"),
            "a receipt never closed": receipt("S2") + "\n```handoff\nsession: S1\nstatus: pending\n",
            "no receipt and prose that names the fence": "run `grep -c '^```handoff' HANDOFFS.md`\n",
        }
        for name, text in fixtures.items():
            with self.subTest(name):
                self.assertEqual(self.ours(text), self.theirs(text))

    def test_both_find_the_same_receipts_in_every_real_ledger(self):
        paths = [SEED, os.path.join(REPO, "HANDOFFS.md")] + sorted(glob.glob(os.path.join(REPO, "docs", "archive", "HANDOFFS*.md")))
        self.assertGreaterEqual(len(paths), 2)
        for p in paths:
            with self.subTest(os.path.relpath(p, REPO)):
                with open(p, encoding="utf-8") as f:
                    text = f.read()
                self.assertEqual(self.ours(text), self.theirs(text))


# ---------------------------------------------------------------------------------------------------------
# The receipt ledger is where the layout resolver finds it. A project keeps HANDOFFS.md at its root
# (legacy) or under methodology/ (new). A project whose runner is under methodology/ alone keeps its
# ledger there, so a HANDOFFS.md at the root is the project's own and is never read as the ledger.
# ---------------------------------------------------------------------------------------------------------

def make_new_repo(status="complete", runner=True, product=False, root_runner=False):
    t = tempfile.mkdtemp()
    sh("git", "init", "-q", ".", cwd=t)
    sh("git", "config", "user.email", "t@e.com", cwd=t)
    sh("git", "config", "user.name", "T", cwd=t)
    sh("git", "config", "commit.gpgsign", "false", cwd=t)
    os.makedirs(os.path.join(t, "methodology"))
    with open(os.path.join(t, "methodology", "HANDOFFS.md"), "w", encoding="utf-8") as f:
        f.write(LEDGER.format(status=status))
    for rel, on in ((os.path.join("methodology", "SESSION_RUNNER.md"), runner), ("SESSION_RUNNER.md", root_runner)):
        if on:
            with open(os.path.join(t, rel), "w", encoding="utf-8") as f:
                f.write("the runner\n")
    if product:
        with open(os.path.join(t, "HANDOFFS.md"), "w", encoding="utf-8") as f:
            f.write("# the project's own hand-off notes\n")
    sh("git", "add", ".", cwd=t)
    sh("git", "commit", "-qm", "c", cwd=t)
    return t


class TheLedgerFollowsTheLayout(unittest.TestCase):
    ARGS = ["--deliverable", "demo", "--outcome", "done", "--well", "a", "--badly", "b", "--predecessor", "c", "--next", "d"]

    def repo(self, **kw):
        r = make_new_repo(**kw) if kw.pop("_new", True) else make_repo()
        self.addCleanup(shutil.rmtree, r, ignore_errors=True)
        return r

    def test_the_resolver_names_each_layouts_ledger_and_refuses_a_half_migrated_tree(self):
        legacy = make_repo()
        self.addCleanup(shutil.rmtree, legacy, ignore_errors=True)
        self.assertEqual(cor.resolve_ledger(legacy)[0], os.path.join(legacy, "HANDOFFS.md"))
        new = self.repo()
        self.assertEqual(cor.resolve_ledger(new)[0], os.path.join(new, "methodology", "HANDOFFS.md"))
        tie = self.repo(product=True)
        self.assertEqual(cor.resolve_ledger(tie)[0], os.path.join(tie, "methodology", "HANDOFFS.md"),
                         "the runner under methodology/ alone decides the tie")
        for kw in (dict(product=True, runner=False), dict(product=True, root_runner=True)):
            half = self.repo(**kw)
            path, found = cor.resolve_ledger(half)
            self.assertIsNone(path, kw)
            self.assertEqual(len(found), 2, "both copies are named")
        empty = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, empty, ignore_errors=True)
        self.assertEqual(cor.resolve_ledger(empty)[0], os.path.join(empty, "HANDOFFS.md"), "no ledger yet: the legacy default")

    def test_the_cli_reads_the_moved_ledger_without_being_told_where_it_is(self):
        new = self.repo()
        p = run_cli(*self.ARGS, cwd=new)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertTrue(p.stdout.startswith("## Close-out report: S2 · 2026-10-03\n"), p.stdout)

    def test_the_cli_still_reads_the_root_ledger_of_a_legacy_project(self):
        legacy = make_repo()
        self.addCleanup(shutil.rmtree, legacy, ignore_errors=True)
        p = run_cli(*self.ARGS, cwd=legacy)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertTrue(p.stdout.startswith("## Close-out report: S2"), p.stdout)

    def test_the_cli_resolves_from_the_named_repository_not_from_where_it_runs(self):
        new = self.repo()
        elsewhere = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, elsewhere, ignore_errors=True)
        p = run_cli(*self.ARGS, "--cwd", new, cwd=elsewhere)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("S2", p.stdout)

    def test_the_cli_run_from_a_subdirectory_finds_the_ledger_at_the_top_of_the_repository(self):
        new = self.repo()
        sub = os.path.join(new, "src", "deep")
        os.makedirs(sub)
        p = run_cli(*self.ARGS, cwd=sub)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("S2", p.stdout)

    def test_a_tie_the_framework_anchor_decides_reads_the_moved_ledger_and_leaves_the_root_file(self):
        tie = self.repo(product=True)
        p = run_cli(*self.ARGS, cwd=tie)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("S2", p.stdout, "the receipt came from the ledger under methodology/, not from the project's own file")

    def test_a_half_migrated_tree_is_refused_naming_both_copies(self):
        for kw in (dict(product=True, runner=False), dict(product=True, root_runner=True)):
            half = self.repo(**kw)
            p = run_cli(*self.ARGS, cwd=half)
            self.assertEqual(p.returncode, 2, kw)
            self.assertTrue(p.stderr.startswith("refused:"), p.stderr)
            self.assertIn("HANDOFFS.md", p.stderr)
            self.assertIn(os.path.join("methodology", "HANDOFFS.md"), p.stderr)
            self.assertEqual(p.stdout, "", "a refusal prints no report")

    def test_an_explicit_ledger_still_wins_over_the_resolver(self):
        new = self.repo()
        own = os.path.join(new, "elsewhere.md")
        with open(own, "w", encoding="utf-8") as f:
            f.write(LEDGER.format(status="complete").replace("session: S2", "session: S9"))
        p = run_cli(*self.ARGS, "--ledger", own, cwd=new)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("S9", p.stdout)

    def test_live_facts_with_no_ledger_given_resolves_from_the_repository_it_is_told(self):
        new = self.repo()
        self.assertEqual(cor.live_facts(cwd=new)["session"], "S2")
        self.assertEqual(cor.live_facts(None, new)["session"], "S2")


class HookInTheNewLayout(HookCase):
    """The Stop / SessionStart hook reads the moved ledger, and its block message names that path."""

    def setUp(self):
        self.repo = make_new_repo("pending")
        self.addCleanup(shutil.rmtree, self.repo, ignore_errors=True)
        self.mod = load(self.TOOL_PATH, "hook_under_test")
        self.sid = "sess-1"
        self.gitdir = os.path.join(self.repo, ".git")
        self.moved = os.path.join(self.repo, "methodology", "HANDOFFS.md")

    def write_ledger(self, text, msg="ledger"):
        with open(self.moved, "w", encoding="utf-8") as f:
            f.write(text)
        sh("git", "add", ".", cwd=self.repo)
        sh("git", "commit", "-qm", msg, cwd=self.repo)

    def report(self):
        return self.mod.render(self.mod.live_facts(self.moved, self.repo), *TEXTS.values())

    def test_a_closed_out_but_unreported_session_blocks_and_the_command_names_the_moved_ledger(self):
        self.start()
        self.close_out()
        r = self.stop("Done.")
        self.assertBlocked(r)
        real = os.path.realpath(self.repo)   # the tool names the repository git reports, which resolves a /var symlink
        self.assertIn("--ledger " + shlex.quote(os.path.join(real, "methodology", "HANDOFFS.md")), r["reason"])
        self.assertNotIn("--ledger " + shlex.quote(os.path.join(real, "HANDOFFS.md")), r["reason"])

    def test_a_clean_report_allows(self):
        self.start()
        self.close_out()
        self.assertIsNone(self.stop(self.report()))

    def test_a_receipt_still_pending_allows(self):
        self.start()
        self.assertIsNone(self.stop("hello"))

    def test_a_half_migrated_tree_allows_quietly_through_the_cli(self):
        with open(os.path.join(self.repo, "HANDOFFS.md"), "w", encoding="utf-8") as f:
            f.write("# the project's own hand-off notes\n")
        os.remove(os.path.join(self.repo, "methodology", "SESSION_RUNNER.md"))
        sh("git", "add", "-A", cwd=self.repo)
        sh("git", "commit", "-qm", "half", cwd=self.repo)
        self.assertIsNone(self.start())
        self.close_out()
        self.assertIsNone(self.stop("Done."), "the hook cannot say which ledger to read, so it adds no message")
        p = self.hook_cli(self.payload("Stop", "Done."))
        self.assertEqual((p.returncode, p.stdout), (0, ""))


class HookInTheLegacyLayoutStillNamesTheRootLedger(HookCase):
    def test_the_command_names_the_root_ledger(self):
        self.start()
        self.close_out()
        r = self.stop("Done.")
        self.assertBlocked(r)
        self.assertIn("--ledger " + shlex.quote(os.path.join(os.path.realpath(self.repo), "HANDOFFS.md")), r["reason"])


if __name__ == "__main__":
    unittest.main()
