#!/usr/bin/env python3
"""Functional tests for starter-kit/methodology_trim.py — the ledger trimmer.

CANONICAL-ONLY. Not in bin/_manifest.py, so adopters do not receive it.

DISCIPLINE THIS FILE IS WRITTEN UNDER (design §11 Phase 1, and this repo's own learnings):

  * PROVE THE FIXTURE FIRST. A test green for a year can assert nothing about its stated case if
    its fixture was never that artifact. Every fixture here has an unmutated control that asserts
    what the fixture IS before anything is asserted about what the code does to it.
  * DRIVE EACH GUARD RED AND WATCH IT FAIL. Green is not evidence until red has been observed.
  * NARROW THE GUARD, DO NOT ONLY DELETE IT. Deleting a guard proves only that it runs. Each
    assertion below also has a NARROWED variant — the plausible weaker implementation — shown to
    PASS the case the full-strength guard catches. That is what makes the strong clause load-bearing.
  * ASSERT ON NAMED FINDINGS, NEVER ON THE EXIT CODE. The exit code is a union over every check
    the tool runs, so adding a check silently re-labels unrelated assertions (design §6.3).

TWO FIXTURES ARE REAL HISTORY, NOT INVENTED — both events happened in this repository:
  L2  `020ba3f^:CHANGELOG.md` — the last tree in which the root ledger still had its pre-v3.0
      scope footer. The commit that archived from it lost that footer, and it is still missing.
  L3  `7a71df0` — the archive that moved 19 receipts AND rewrote the RETAINED S22 receipt in the
      same commit, making "the move was verbatim" unfalsifiable.
"""

import ast
import hashlib
import importlib.util
import os
import re
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True          # no starter-kit/__pycache__ from this import

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
TRIM_PY = REPO / "starter-kit" / "methodology_trim.py"

_spec = importlib.util.spec_from_file_location("methodology_trim", str(TRIM_PY))
mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mod)


def show(ref):
    p = subprocess.run(["git", "-C", str(REPO), "show", ref], stdout=subprocess.PIPE,
                       stderr=subprocess.DEVNULL)
    return None if p.returncode else p.stdout.decode("utf-8")


def records_of(text, spec):
    z = mod.classify_zones(text, spec, mod.Result("x"))
    return z.records() if z else []


# The CHANGELOG seed as it shipped before ledger-format 2 — frozen, byte for byte. Its rules text,
# fenced example entries included, moves to FRAMEWORK_APPARATUS.md §The Action Ledger, so the live
# seed stops carrying record-shaped lines inside fences; every adopter seeded before then still
# carries them. The fence-awareness controls run against this copy. A file rather than a pinned
# sha, because a fork clone may not hold the sha; its git blob id is asserted instead.
SEED_CL_FORMAT_1 = REPO / "tools" / "fixtures" / "seed-CHANGELOG-ledger-format-1.md"
SEED_CL_FORMAT_1_BLOB = "47bc848591fb4ee6906dde885c28f53348af0f26"


def seed_cl_format_1():
    return SEED_CL_FORMAT_1.read_text(encoding="utf-8")


# =============================================================================================
# SYNTHETIC FIXTURES — portable stand-ins for this repository's own archive events.
#
# UPSTREAM PORT. L1/L2/L3 were originally driven by two commits in the canonical fork's history:
# `020ba3f`, a CHANGELOG archive that carried the scope footer out of the live file, and
# `7a71df0`, a HANDOFFS archive that bundled a record edit with the move. Neither is reachable in
# any other clone, so the whole L-series could only run in one repository — including for an
# adopter who installs the trimmer and wants to know it works.
#
# These reproduce the STRUCTURAL PROPERTIES those events supplied, never their bytes:
#   * SYNTHETIC_CHANGELOG — front matter, records, and a NON-EMPTY footer carrying a rebasable
#     `](link)`. The link is load-bearing: it is what makes the footer-moved clause detectable
#     through `transform_record`, and a footer without one silently weakens that test.
#   * SYNTHETIC_BEFORE / _AFTER / _SHARD — a 25 = 6 + 19 partition in which one RETAINED record
#     was edited. Counts partition; content does not. That is precisely what made `7a71df0` the
#     event worth testing against.
#
# The original docstrings warned that "a synthetic one tests the test". That warning is ANSWERED,
# not waved away, by TestSyntheticFixtureControls below: it proves each fixture actually carries
# the property the tests rely on, and that the assertions still go RED against it. A fixture
# nobody has driven red is not a fixture.
# =============================================================================================

SYNTHETIC_CHANGELOG = (
    "# Changelog\n"
    "\n"
    "Front-matter prose. A trim pins this zone and must never move it.\n"
    "\n"
    "### 2026-01-03 · [ad hoc] third\n"
    "\n"
    "body three\n"
    "\n"
    "### 2026-01-02 · [ad hoc] second\n"
    "\n"
    "body two\n"
    "\n"
    "### 2026-01-01 · [ad hoc] first\n"
    "\n"
    "body one\n"
    "\n"
    "---\n"
    "\n"
    "**Release history before v1.0:** not re-narrated here — see\n"
    "[`docs/RELEASE_HISTORY.md`](docs/RELEASE_HISTORY.md) for the per-version entries.\n"
)


def _syn_receipt(n, extra=""):
    """One HANDOFFS-shaped record. `extra` makes an otherwise identical record differ."""
    return "```handoff\nsession: S%d\ndate: 2026-01-%02d\nstatus: complete%s\n```\n\n" % (
        n, n, extra)


# 25 = 6 retained + 19 archived, with retained record [0] EDITED across the move — the shape of a
# close-out finalised in the same commit as the archive write.
SYNTHETIC_BEFORE = [_syn_receipt(i) for i in range(1, 26)]
SYNTHETIC_AFTER = ([_syn_receipt(1, "\nnote: finalised at close-out")]
                   + SYNTHETIC_BEFORE[1:6])
SYNTHETIC_SHARD = SYNTHETIC_BEFORE[6:]


# The token the two shipped seeds carry until first real use. The TOOL no longer reads it — an
# exemption keyed on it left one shape of F1 uncovered — see the 120-entry sealed-table-row test
# below — so this is
# purely a fixture token here, used to build files that DO carry the marker and must be judged on
# their contents anyway.
SEED_SENTINEL_TOKEN = "METHODOLOGY-SEED-SENTINEL"


def mod_seed_sentinel():
    return SEED_SENTINEL_TOKEN


def negations_of(text, spec):
    """Fence-aware count for the spec's seed negation. 0 when none is declared."""
    if spec.seed_negation is None:
        return 0
    return sum(1 for i, s, inside, _ in mod.fence_scan(text.splitlines())
               if not inside and spec.seed_negation.match(s))


def probe_hits_of(text, spec):
    """[(1-based line, line)] for the spec's content probe, fence-aware. [] when none declared.

    Reimplemented here rather than called through the module: an assertion computed by the same
    code it is testing cannot fail. This walks the module's fence_scan — the shared primitive the
    production path also uses — but applies the predicate itself.
    """
    if spec.content_probe is None:
        return []
    out = []
    for i, s, inside, _info in mod.fence_scan(text.splitlines()):
        if not inside and spec.content_probe.search(s):
            out.append((i + 1, s))
    return out


CL = mod.LEDGERS["CHANGELOG.md"]
HF = mod.LEDGERS["HANDOFFS.md"]


def live_handoffs_declares_the_regen_field():
    """True iff the live root HANDOFFS.md carries HANDOFFS.md's declared regenerated-count sentence.

    UPSTREAM-PORT PRECONDITION. `LEDGERS["HANDOFFS.md"]` declares one regenerated field, the retained
    receipt count. A repository that keeps every receipt declares no retention policy and so carries
    no count to regenerate — upstream's root HANDOFFS.md is exactly that. The two tests below use the
    REAL field on the REAL front matter deliberately (a synthetic anchor would test the test), so they
    have no fixture there and must skip rather than fail.

    Read from the RAW FILE with the declared pattern, never from `classify_zones(...).front`: a
    precondition computed by the code under test would agree with a broken zone-splitter and convert
    a real defect into a silent skip. Reading raw is also the SAFE direction — it is true at least as
    often as the front-zone form, so a sentence present but mis-zoned still RUNS the test and fails
    its `assertIsNotNone` control, which is the signal we want rather than a skip.
    """
    try:
        raw = (REPO / "HANDOFFS.md").read_text(encoding="utf-8")
    except OSError:
        return False
    return HF.regenerated[0][1].search(raw) is not None


# =============================================================================================
# Controls — prove the fixtures before asserting anything about the code.
# =============================================================================================

class TestFixtureControls(unittest.TestCase):

    def test_L2_fixture_really_carries_a_footer_worth_pinning(self):
        """A fixture nobody has checked is an assumption. SYNTHETIC_CHANGELOG is only a fixture for
        the L2 clauses if its footer is genuinely IN the footer zone and genuinely rebasable."""
        z = mod.classify_zones(SYNTHETIC_CHANGELOG, CL, mod.Result("x"))
        self.assertEqual(len(z.starts), 3, "fixture must hold 3 records")
        self.assertTrue(z.footer.strip(), "the L2 fixture is only a fixture if a footer exists")
        self.assertIn("Release history before v1.0", z.footer,
                      "the phrase must be in the FOOTER zone, not merely in the file")
        self.assertIn("](", z.footer,
                      "control: the footer must carry a rebasable link, or the footer-moved clause "
                      "is tested only in its verbatim form and the transform path goes uncovered")
        self.assertEqual(z.front + "".join(z.records()) + z.footer, SYNTHETIC_CHANGELOG,
                         "control: the zones must partition the fixture exactly")

    def test_L2_fixture_can_actually_exhibit_the_loss_it_stands_for(self):
        """The insight the original fork-history version carried, kept and made portable.

        That version asserted a real footer had left a real live file and still had not come back.
        The transferable half is WHY zones were needed at all: a whole-file substring grep cannot
        tell "the footer is present" from "something merely quotes it", and that ambiguity is what
        made the loss invisible. Asserted here on the fixture rather than on one repository's
        history, so it runs in any clone."""
        z = mod.classify_zones(SYNTHETIC_CHANGELOG, CL, mod.Result("x"))
        phrase = "Release history before v1.0"

        # The loss shape: footer gone from live, present in the shard.
        lost_live = z.front + "".join(z.records())
        shard = "shard body\n" + z.footer
        r = mod.Result("x")
        ok = mod.assert_L2(z, z.front + "PTR\n", "", shard, ["PTR\n"], [], r)
        self.assertFalse(ok, "the fixture must be able to go RED, or it proves nothing")
        self.assertIn("L2_FOOTER_MOVED", r.codes)

        # ...and the control that justifies zones over grep: a record that merely QUOTES the
        # phrase makes a whole-file search green while the footer is genuinely gone.
        quoting = lost_live + "### 2026-01-04 · [ad hoc] quoting\n\nwe removed the %s line\n" % phrase
        self.assertIn(phrase, quoting, "a whole-file grep still finds it — the false positive")
        zq = mod.classify_zones(quoting, CL, mod.Result("x"))
        self.assertNotIn(phrase, zq.footer, "but the FOOTER zone correctly reports it gone")

    def test_L3_fixture_is_a_partition_that_bundled_an_edit_with_the_move(self):
        """The counts DO partition, so any L3 failure is about record BYTES, not a miscount. That
        is the whole reason this triple is the interesting one."""
        b, a, s = SYNTHETIC_BEFORE, SYNTHETIC_AFTER, SYNTHETIC_SHARD
        self.assertEqual((len(b), len(a), len(s)), (25, 6, 19),
                         "fixture must be the 25 = 6 + 19 partition the design describes")
        self.assertEqual(len(a) + len(s), len(b), "control: the counts partition")
        edited = [i for i, (x, y) in enumerate(zip(b, a)) if x != y]
        self.assertEqual(edited, [0],
                         "exactly one RETAINED record differs, and it is the frontier one — the "
                         "close-out-finalised-in-the-trim-commit shape")
        self.assertEqual(s, b[6:], "control: the archived records themselves are untouched")

    def test_the_frozen_seed_fixture_is_the_seed_as_shipped_before_ledger_format_2(self):
        """Prove the fixture first: it is frozen, so it must still be exactly those bytes."""
        data = SEED_CL_FORMAT_1.read_bytes()
        blob = hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()
        self.assertEqual(blob, SEED_CL_FORMAT_1_BLOB,
                         "the fixture is frozen: it must stay the pre-ledger-format-2 seed")

    def test_seed_files_hold_zero_records_under_the_declared_grammar(self):
        """Fence-awareness control. Both seeds contain record-shaped lines that are NOT records.

        The CHANGELOG half reads the frozen pre-ledger-format-2 seed, which every adopter seeded
        before that format still holds. The live seed need not carry the fenced examples, but it
        must hold no records either."""
        cl_seed = seed_cl_format_1()
        hf_seed = (REPO / "starter-kit" / "HANDOFFS.md").read_text(encoding="utf-8")
        live_cl = (REPO / "starter-kit" / "CHANGELOG.md").read_text(encoding="utf-8")
        self.assertEqual(len(re.findall(r"(?m)^### 20", cl_seed)), 3,
                         "the seed must still contain the fenced examples this guards against")
        self.assertEqual(len(re.findall(r"(?m)^```handoff", hf_seed)), 1)
        self.assertEqual(records_of(cl_seed, CL), [], "a freshly seeded ledger has no records")
        self.assertEqual(records_of(hf_seed, HF), [], "a freshly seeded ledger has no records")
        self.assertEqual(records_of(live_cl, CL), [], "a freshly seeded ledger has no records")

    def test_a_fence_blind_scan_would_have_trimmed_the_seed(self):
        """NARROWED: drop fence-awareness and the day-one hazard reappears."""
        cl_seed = seed_cl_format_1()
        naive = [ln for ln in cl_seed.splitlines() if CL.record_start.match(ln)]
        self.assertEqual(len(naive), 3,
                         "a fence-blind scanner finds 3 'records' in a file that has none")


# =============================================================================================
# L1 — records-zone concatenation identity
# =============================================================================================

class TestL1(unittest.TestCase):

    def setUp(self):
        self.before = [ "### 2026-01-0%d · [ad hoc] r%d\n\nbody %d\n\n" % (i, i, i)
                        for i in range(1, 6) ]

    def test_green_on_a_clean_partition(self):
        r = mod.Result("x")
        ok = mod.assert_L1(self.before, self.before[:2],
                           [mod.transform_record(x) for x in self.before[2:]], r)
        self.assertTrue(ok)
        self.assertNotIn("L1_MISMATCH", r.codes)

    def test_red_when_a_record_is_dropped(self):
        r = mod.Result("x")
        ok = mod.assert_L1(self.before, self.before[:2],
                           [mod.transform_record(x) for x in self.before[3:]], r)
        self.assertFalse(ok)
        self.assertIn("L1_MISMATCH", r.codes)

    def test_red_when_a_record_is_duplicated(self):
        r = mod.Result("x")
        dup = self.before[2:] + [self.before[4]]
        ok = mod.assert_L1(self.before, self.before[:2], [mod.transform_record(x) for x in dup], r)
        self.assertFalse(ok)
        self.assertIn("L1_MISMATCH", r.codes)

    def test_red_on_the_operand_order_the_design_specifies(self):
        """The ratified §4.2 formula puts the shard FIRST. These ledgers are newest-on-top, so that
        order is wrong — and it fails with the CORRECT TOTAL LENGTH, which is why the mutation below
        matters. This is the defect the first build of this tool shipped and L1 caught."""
        swapped = "".join(mod.invert_record(mod.transform_record(x)) for x in self.before[2:]) \
                  + "".join(self.before[:2])
        original = "".join(self.before)
        self.assertEqual(len(swapped), len(original), "the swap conserves length — that is the trap")
        self.assertNotEqual(swapped, original)

    def test_NARROWED_length_only_L1_passes_the_operand_swap(self):
        """A plausible weaker L1 — compare byte LENGTH — is green on the real defect above."""
        swapped = "".join(self.before[2:]) + "".join(self.before[:2])
        original = "".join(self.before)
        self.assertEqual(len(swapped), len(original))      # narrowed guard: PASSES
        r = mod.Result("x")                                # full-strength guard: REFUSES
        mod.assert_L1(self.before, self.before[2:], [mod.transform_record(x) for x in self.before[:2]], r)
        self.assertIn("L1_MISMATCH", r.codes)

    def test_red_on_an_archive_that_edited_a_retained_record(self):
        """The shape `7a71df0` had: counts partition, one retained record altered. L1 must refuse
        it on the CONCATENATION, independently of L3's partition check."""
        b, a, s = SYNTHETIC_BEFORE, SYNTHETIC_AFTER, SYNTHETIC_SHARD
        r = mod.Result("x")
        self.assertFalse(mod.assert_L1(b, a, [mod.transform_record(x) for x in s], r))
        self.assertIn("L1_MISMATCH", r.codes)


# =============================================================================================
# L2 — zone pinning. The assertion whose absence cost a paragraph.
# =============================================================================================

class TestL2(unittest.TestCase):

    def setUp(self):
        self.text = SYNTHETIC_CHANGELOG
        self.z = mod.classify_zones(self.text, CL, mod.Result("x"))

    def test_green_when_the_footer_stays_live_and_out_of_the_shard(self):
        r = mod.Result("x")
        ok = mod.assert_L2(self.z, self.z.front + "PTR\n", self.z.footer,
                           "shard body with no footer", ["PTR\n"], [], r)
        self.assertTrue(ok, [f.message for f in r.findings])

    def test_red_when_the_footer_migrates_into_the_shard(self):
        """The `020ba3f` loss, reproduced: footer gone from live, present in the shard."""
        r = mod.Result("x")
        ok = mod.assert_L2(self.z, self.z.front + "PTR\n", "",
                           "shard body\n" + self.z.footer, ["PTR\n"], [], r)
        self.assertFalse(ok)
        self.assertIn("L2_FOOTER_ALTERED", r.codes)
        self.assertIn("L2_FOOTER_MOVED", r.codes)

    def test_red_when_the_footer_is_DUPLICATED_into_the_shard(self):
        """Isolates the 'absent from the shard' clause: live keeps it, the shard also gets it. The
        footer-identical clause alone is green here."""
        r = mod.Result("x")
        ok = mod.assert_L2(self.z, self.z.front + "PTR\n", self.z.footer,
                           "shard body\n" + self.z.footer, ["PTR\n"], [], r)
        self.assertFalse(ok)
        self.assertIn("L2_FOOTER_MOVED", r.codes)
        self.assertNotIn("L2_FOOTER_ALTERED", r.codes)

    def test_NARROWED_footer_identical_only_passes_the_duplication(self):
        """The plausible weaker L2 — 'is the footer still in the live file?' — is green while the
        same bytes have ALSO been frozen into a shard that must never carry them."""
        self.assertEqual(self.z.footer, self.z.footer)            # narrowed guard: PASSES
        r = mod.Result("x")                                       # full-strength guard: REFUSES
        mod.assert_L2(self.z, self.z.front + "PTR\n", self.z.footer,
                      "shard\n" + self.z.footer, ["PTR\n"], [], r)
        self.assertIn("L2_FOOTER_MOVED", r.codes)

    def test_red_when_front_matter_changes_outside_the_declared_spans(self):
        tampered = self.z.front.replace("Changelog", "Chnagelog", 1) + "PTR\n"
        r = mod.Result("x")
        ok = mod.assert_L2(self.z, tampered, self.z.footer, "shard", ["PTR\n"], [], r)
        self.assertFalse(ok)
        self.assertIn("L2_FRONTMATTER_UNDECLARED", r.codes)

    def test_a_declared_regenerated_field_is_permitted_and_confined(self):
        if not live_handoffs_declares_the_regen_field():
            self.skipTest("fixture absent: the live root HANDOFFS.md carries no match for "
                          "HANDOFFS.md's declared regenerated-count field")
        """Uses the REAL declared field on the REAL front matter — not a synthetic anchor, because
        a synthetic one tests the test. HANDOFFS.md declares its retained-receipt count regenerated,
        and that count has already drifted by hand, which is why it is declared at all.

        The probe value must differ from whatever the live count currently reads, computed rather
        than hardcoded: a hardcoded literal (this test's own prior form used `3`) is exactly the
        kind of coupling to real, mutable ledger content this repo's own precedent warns about
        (S63's `test_L2_fixture_loss_actually_happened_and_is_still_unrepaired`) — and it went
        live here, not hypothetically: S64's own HANDOFFS.md archive set the real count to 3, the
        very literal this test had hardcoded, making `old == new` and silencing the assertion this
        test exists to make."""
        hf_text = (REPO / "HANDOFFS.md").read_text(encoding="utf-8")
        zh = mod.classify_zones(hf_text, HF, mod.Result("x"))
        name, rx, _fn = HF.regenerated[0]
        m = rx.search(zh.front)
        self.assertIsNotNone(m, "control: the declared field must exist in the live front matter")
        old = m.group(2)
        probe = int(old) + 1  # guaranteed to differ from `old`, whatever `old` currently is

        r = mod.Result("x")
        new_front, reversals = mod.apply_regenerated(zh.front, HF, {"retained": probe}, r)
        self.assertIn("FRONTMATTER_FIELD_REGENERATED", r.codes)
        self.assertNotEqual(new_front, zh.front, "control: the field really changed")
        self.assertEqual(reversals[0][1], old)

        r2 = mod.Result("x")
        ok = mod.assert_L2(zh, new_front + "PTR\n", zh.footer, "shard", ["PTR\n"], reversals, r2)
        self.assertTrue(ok, [f.message for f in r2.findings])

    def test_a_regenerated_field_does_not_license_an_edit_elsewhere(self):
        if not live_handoffs_declares_the_regen_field():
            self.skipTest("fixture absent: the live root HANDOFFS.md carries no match for "
                          "HANDOFFS.md's declared regenerated-count field")
        """NARROWED: the carve-out must not become a blanket permit for front-matter edits."""
        hf_text = (REPO / "HANDOFFS.md").read_text(encoding="utf-8")
        zh = mod.classify_zones(hf_text, HF, mod.Result("x"))
        name, rx, _fn = HF.regenerated[0]
        old = rx.search(zh.front).group(2)
        r = mod.Result("x")
        new_front, reversals = mod.apply_regenerated(zh.front, HF, {"retained": int(old) + 1}, r)
        tampered = new_front.replace("prepend-only", "prepend-onlyX", 1) + "PTR\n"
        self.assertNotEqual(tampered, new_front + "PTR\n", "control: the tamper must apply")
        r2 = mod.Result("x")
        ok = mod.assert_L2(zh, tampered, zh.footer, "shard", ["PTR\n"], reversals, r2)
        self.assertFalse(ok)
        self.assertIn("L2_FRONTMATTER_UNDECLARED", r2.codes)

    def test_red_when_the_pointer_block_is_missing(self):
        r = mod.Result("x")
        ok = mod.assert_L2(self.z, self.z.front, self.z.footer, "shard", ["PTR\n"], [], r)
        self.assertFalse(ok)
        self.assertIn("L2_POINTER_MISSING", r.codes)


# =============================================================================================
# L3 — record partition by identity, order and bytes.
# =============================================================================================

class TestL3(unittest.TestCase):

    def setUp(self):
        self.before = list(SYNTHETIC_BEFORE)
        self.after = list(SYNTHETIC_AFTER)
        self.shard = list(SYNTHETIC_SHARD)

    def test_green_on_a_pure_partition_of_the_same_fixture(self):
        r = mod.Result("x")
        ok = mod.assert_L3(self.before, self.before[:6], self.before[6:], r)
        self.assertTrue(ok, [f.message for f in r.findings])

    def test_red_on_the_real_event_that_edited_a_retained_record(self):
        r = mod.Result("x")
        ok = mod.assert_L3(self.before, self.after, self.shard, r)
        self.assertFalse(ok, "the real 7a71df0 archive was not a pure move; L3 must refuse it")
        self.assertIn("L3_RECORD_ALTERED", r.codes)

    def test_NARROWED_count_only_L3_passes_the_real_event(self):
        """The plausible weaker L3 — 'do the counts partition?' — is green on the event that
        actually shipped a co-mingled edit. Counts are exactly what that event preserved."""
        self.assertEqual(len(self.after) + len(self.shard), len(self.before))   # narrowed: PASSES
        r = mod.Result("x")                                                     # full: REFUSES
        mod.assert_L3(self.before, self.after, self.shard, r)
        self.assertIn("L3_RECORD_ALTERED", r.codes)

    def test_red_on_a_boundary_shift_that_L1_cannot_see(self):
        """L3's independent value: move a line from the end of one record to the start of the next.
        The concatenation is unchanged, so L1 is green; the partition is not, so L3 refuses."""
        recs = ["### 2026-01-01 · [ad hoc] a\n\nalpha\n", "### 2026-01-02 · [ad hoc] b\n\nbeta\n"]
        shifted = [recs[0][:-len("alpha\n")], "alpha\n" + recs[1]]
        self.assertEqual("".join(shifted), "".join(recs), "control: bytes are conserved")
        r1 = mod.Result("x")
        self.assertTrue(mod.assert_L1(recs, shifted[:1],
                                      [mod.transform_record(shifted[1])], r1), "L1 is blind here")
        r3 = mod.Result("x")
        self.assertFalse(mod.assert_L3(recs, shifted[:1], shifted[1:], r3))
        self.assertIn("L3_RECORD_ALTERED", r3.codes)

    def test_red_when_order_is_reversed(self):
        r = mod.Result("x")
        ok = mod.assert_L3(self.before, self.before[:6][::-1], self.before[6:], r)
        self.assertFalse(ok)
        self.assertIn("L3_RECORD_ALTERED", r.codes)


# =============================================================================================
# The transform — the domain predicate IS the contract.
# =============================================================================================

class TestTransform(unittest.TestCase):

    def test_only_root_relative_targets_are_rebased(self):
        src = ("see [a](CLAUDE.md) and [b](https://example.com/x) and [c](#frag) and\n"
               "[d](../up.md) and [e](/abs.md) and [f](docs/x.md#y)\n")
        out = mod.transform_record(src)
        self.assertIn("](../../CLAUDE.md)", out)
        self.assertIn("](../../docs/x.md#y)", out)
        self.assertIn("](https://example.com/x)", out, "absolute URLs must never be prefixed")
        self.assertIn("](#frag)", out)
        self.assertIn("](../up.md)", out)
        self.assertIn("](/abs.md)", out)

    def test_the_naive_key_would_corrupt_absolute_urls(self):
        """NARROWED: key on `](` alone, which is what the design measured as corrupting 14 URLs."""
        src = "[b](https://example.com/x)\n"
        naive = re.sub(r"\]\(([^)\s]*)\)", lambda m: "](../../%s)" % m.group(1), src)
        self.assertIn("](../../https://example.com/x)", naive)          # narrowed: CORRUPTS
        self.assertIn("](https://example.com/x)", mod.transform_record(src))   # full: leaves it

    def test_links_inside_fences_and_code_spans_are_untouched(self):
        """The code-span target must be ROOT-RELATIVE, or the assertion is inert.

        The first version of this test used `](../../x.md)` inside the span — but `_in_domain`
        already refuses any `../`-prefixed target, so `code_span_ranges` did no work and the whole
        span mechanism could be deleted with the suite still green. `](CONTEXT.md)` is in-domain,
        so only the span exclusion can save it.
        """
        src = ("prose [a](CLAUDE.md)\n"
               "a code span `](CONTEXT.md)` explaining the rebase\n"
               "```sh\n[b](CLAUDE.md)\n```\n")
        self.assertTrue(mod._in_domain("CONTEXT.md"),
                        "control: the span's target must be one the transform WOULD rewrite")
        out = mod.transform_record(src)
        self.assertIn("](../../CLAUDE.md)", out, "control: the prose link IS rewritten")
        self.assertIn("`](CONTEXT.md)`", out, "an inline code span must not be rewritten")
        self.assertIn("```sh\n[b](CLAUDE.md)\n```", out, "a fenced block must not be rewritten")

    def test_round_trip_is_the_identity_on_a_record_corpus(self):
        recs = records_of("".join(SYNTHETIC_SHARD), HF)
        self.assertGreater(len(recs), 10, "control: the corpus must be non-trivial")
        for rec in recs:
            self.assertEqual(mod.invert_record(mod.transform_record(rec)), rec)

    def test_a_record_carrying_an_already_relative_target_is_refused(self):
        r = mod.Result("x")
        ok = mod.check_invertible(["### 2026-01-01 · [ad hoc] x\n\n[a](../../already.md)\n"], r)
        self.assertFalse(ok)
        self.assertIn("TRANSFORM_NOT_INVERTIBLE", r.codes)


# =============================================================================================
# Zones
# =============================================================================================

class TestZones(unittest.TestCase):

    def test_unclassified_trailing_content_aborts_a_footer_none_family(self):
        text = ("# H\n\n---\n\n```handoff\nsession: S1\ndate: 2026-01-01\n```\n\n"
                "prose belonging to S1\n\n---\n\n**A trailing paragraph nobody declared.**\n")
        r = mod.Result("x")
        z = mod.classify_zones(text, HF, r)
        self.assertIsNone(z)
        self.assertIn("ZONE_UNCLASSIFIED", r.codes)
        self.assertEqual(r.exit, 2)

    def test_handoff_trailing_prose_belongs_to_its_record(self):
        text = ("# H\n\n```handoff\nsession: S1\ndate: 2026-01-01\n```\n\nSelf-score 8/10.\n")
        recs = records_of(text, HF)
        self.assertEqual(len(recs), 1)
        self.assertIn("Self-score 8/10.", recs[0],
                      "23% of the HANDOFFS payload lives outside the fences")

    def test_a_four_backtick_wrapper_hides_its_inner_handoff_fence(self):
        text = "# H\n\n````\n```handoff\nsession: S1\n```\n````\n"
        self.assertEqual(records_of(text, HF), [])


# =============================================================================================
# The trigger — the two metrics take different FORMS.
# =============================================================================================

class TestTrigger(unittest.TestCase):

    def test_the_line_form_transplanted_onto_bytes_is_unreachable(self):
        """Design §5.2, mechanised: 'cut until back above 30' cannot be satisfied on the byte
        metric at ANY budget, even trimming to a single record. A trimmer using it would trim to
        empty and still report the trigger unsatisfied."""
        slope, floor = 12472, 2025 + 3767
        for budget in (52927, 65536, 131072, 262144):
            self.assertLess((budget - floor) / float(slope), 30,
                            "budget %d must NOT reach 30 units of byte-headroom" % budget)

    def test_the_byte_form_is_a_level_with_hysteresis_and_terminates(self):
        t = mod.Trigger()
        t.budget = 65536
        t.size_bytes = 200000
        self.assertTrue(t.byte_fires)
        self.assertFalse(t.stops(40000), "above half budget must not stop")
        self.assertTrue(t.stops(32000), "at or below half budget must stop")

    def test_the_read_cap_arm_can_stop_and_is_not_vestigial(self):
        """`read_ok` is the looser arm at the SHIPPED budget, so a test that only exercises the
        default budget cannot tell whether it is wired at all. Raise the budget past the read cap
        — which `--budget-bytes` lets an adopter do — and it must be what binds."""
        t = mod.Trigger()
        t.budget = 65536
        self.assertTrue(t.stops(1000), "well under both arms must stop")
        loose = mod.Trigger()
        loose.budget = 400000                       # half of this is 200,000 B: byte_ok alone passes
        self.assertTrue(loose.stops(1000), "under both arms, a raised budget still stops")
        self.assertFalse(loose.stops(mod.READ_CAP_BYTES + 1),
                         "past the read cap must NOT stop even when the byte arm is satisfied")
        self.assertTrue(loose.stops(mod.READ_CAP_BYTES),
                        "exactly at the read cap must stop — the boundary is inclusive")

    def test_fires_if_either_metric_fires(self):
        t = mod.Trigger()
        t.budget = 10 ** 9                          # byte arm cannot fire
        t.size_bytes = mod.READ_CAP_BYTES + 1
        self.assertTrue(t.read_fires, "the read metric alone must be able to fire")
        self.assertTrue(t.fires)
        t2 = mod.Trigger()
        t2.budget = 100
        t2.size_bytes = 500                         # under the read cap, over the budget
        self.assertLess(t2.size_bytes, mod.READ_CAP_BYTES, "control: the read arm must be quiet")
        self.assertFalse(t2.read_fires)
        self.assertTrue(t2.fires, "the byte metric alone must be able to fire")

    def test_the_read_cap_is_derived_and_not_a_written_literal(self):
        """Phase B's structural promise: no opaque boundary is published. If someone replaces the
        product with a hardcoded number, this fails."""
        self.assertEqual(mod.READ_CAP_BYTES,
                         int(mod.READ_CAP_TOKENS * mod.MIN_BYTES_PER_TOKEN))
        self.assertFalse(hasattr(mod, "READ_CAP_LINES"),
                         "the line-denominated cap was removed in Phase B, not renamed")
        for gone in ("LINE_FIRE_BELOW", "LINE_STOP_ABOVE"):
            self.assertFalse(hasattr(mod, gone),
                             "%s was DELETED with the line arm, not re-tuned" % gone)


# =============================================================================================
# End to end, in a scratch repo.
# =============================================================================================

def sh(cwd, *args):
    # stdin is /dev/null, never inherited: a command that reads it (`git hash-object --stdin`) then
    # reads an empty input instead of waiting on whatever the suite was started from. Inherited, it
    # hung a full run of this file for three days with no output and no error.
    return subprocess.run(list(args), cwd=str(cwd), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, text=True)


FOOTER = ("\n---\n\n**Release history before v3.0:** not re-narrated here — see\n"
          "[`CLAUDE.md` §Versioning](CLAUDE.md#versioning). This ledger is prepend-only.\n")


# ⚠ `body` GREW 3,500 -> 7,000 AT PHASE C2, AND THE REASON IS NOT COSMETIC. These fixtures must be
# large enough to FIRE the shipped trigger, and C2 raised it from 65,536 B to 196,608 B. At the old
# size make_repo() produced ~108 KB, which fired the old byte arm and is silent under the new one:
# 22 tests in this file went red as [NOTHING_TO_DO], every one of them about shard mechanics, SRF,
# or losslessness rather than about calibration.
#
# THE ALTERNATIVE WAS CONSIDERED AND REJECTED, recorded so it is not re-litigated: passing
# `--budget-bytes 65536` at each call site would have held every downstream number byte-identical
# and made these tests immune to future recalibration. It was rejected because it would leave the
# SHIPPED configuration unexercised end-to-end — every trim in this file would run at a budget no
# adopter has — which is the "a guard you can walk around by picking a parameter" shape this repo
# already has a learning about. Growing the fixture keeps the default on the tested path.
#
# Measured after the change: 123 tests pass, and the fixture is NON-VACUOUS — make_repo() yields
# 213,704 B against a 196,608 B trigger, --check reports FIRES, and a real --write lands at
# 93,909 B, inside (READ_CAP_BYTES, CLASS_A_STOP_BYTES]. Retained-record counts moved 9 -> 13; no
# assertion in this file encodes either number, which is why nothing needed hand-editing.
def make_repo(tmp, n_records=30, body=7000, footer=False):
    p = Path(tmp)
    (p / "docs" / "archive").mkdir(parents=True)
    entries = "".join(
        "### 2026-01-%02d · [ad hoc] entry %d\n\n"
        "see [the runner](SESSION_RUNNER.md), [abs](https://example.com/a) and [frag](#f)\n"
        "%s\n\n" % (i % 28 + 1, i, "x" * body)
        for i in range(n_records))
    (p / "CHANGELOG.md").write_text(
        "# Changelog\n\nFront matter prose about [the runner](SESSION_RUNNER.md).\n"
        "Retained entries: **0**.\n\n---\n\n"
        "## 2026-01\n\n" + entries + (FOOTER if footer else ""), encoding="utf-8")
    sh(p, "git", "init", "-q", ".")
    sh(p, "git", "config", "user.email", "t@t")
    sh(p, "git", "config", "user.name", "T")
    sh(p, "git", "add", "-A")
    sh(p, "git", "commit", "-qm", "seed")
    return p


# `hf_body` grew 1,200 -> 34,000 at Phase C2, for the reason stated above make_repo(). Measured:
# HANDOFFS.md is 205,662 B, over the 196,608 B trigger, and --check reports FIRES.
def make_handoff_repo(tmp, n_hf_records=6, hf_body=34000, n_cl_records=3, cl_body=50):
    """A repo holding BOTH ledgers, seeded in ONE commit — HANDOFFS.md fence-kind records with the
    real declared regen field (`This file currently holds **N**`), plus a minimal CHANGELOG.md
    (check_P1's ledger_rel_for() is hardcoded to CHANGELOG.md regardless of which file is trimmed,
    and insert_ledger_entry() writes into it even when trimming HANDOFFS.md — both need it to
    exist and parse). One commit, not two, so the P1 undocumented-set is empty at trim time: a
    second commit adding HANDOFFS.md after CHANGELOG.md's own commit would itself be undocumented.
    """
    p = Path(tmp)
    (p / "docs" / "archive").mkdir(parents=True)
    cl_entries = "".join(
        "### 2026-01-%02d · [ad hoc] entry %d\n\nbody %s\n\n" % (i % 28 + 1, i, "x" * cl_body)
        for i in range(n_cl_records))
    (p / "CHANGELOG.md").write_text(
        "# Changelog\n\nFront matter.\nRetained entries: **0**.\n\n---\n\n"
        "## 2026-01\n\n" + cl_entries, encoding="utf-8")

    def hf_rec(i):
        return (
            "```handoff\n"
            "session: S%d\n"
            "date: 2026-01-%02d\n"
            "status: complete\n"
            "active_task: x\n"
            "what_was_done: %s\n"
            "next_steps: n\n"
            "key_files: k\n"
            "gotchas: g\n"
            "runtime_smoke: r\n"
            "changelog_ref: c\n"
            "commit: %040x\n"
            "```\n"
            "Self-score **8/10.** commentary about session %d.\n\n"
            % (i, n_hf_records - i, "x" * hf_body, i, i)
        )

    hf_entries = "---\n\n".join(hf_rec(i) for i in range(n_hf_records))
    (p / "HANDOFFS.md").write_text(
        "# Handoff Receipts\n\nThis file currently holds **0**.\n\n---\n\n" + hf_entries,
        encoding="utf-8")
    sh(p, "git", "init", "-q", ".")
    sh(p, "git", "config", "user.email", "t@t")
    sh(p, "git", "config", "user.name", "T")
    sh(p, "git", "add", "-A")
    sh(p, "git", "commit", "-qm", "seed")
    return p


def run_trim(repo, *args):
    return subprocess.run([sys.executable, str(TRIM_PY)] + list(args), cwd=str(repo),
                          stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          text=True)


# =============================================================================================
# A trim must not change who can read the files it rewrites (issue #100, "smaller point").
#
# `atomic_write` made its temp file with `tempfile.mkstemp`, which creates it 0600 and in the group a
# new file in that directory gets, then `os.replace`d it over the target. So every trim returned the live
# ledger at 0600 and wrote each new shard at 0600, and a project whose files are group-shared lost
# the group's read access on the first trim. Git records only the executable bit, so no commit
# shows it; this class is the only guard.
#
# The rule: an EXISTING file keeps its permission bits and, best effort, its group; a NEW file gets
# what an ordinary file creation would (0666 & ~umask); the verify script stays 0755.
# =============================================================================================

@unittest.skipIf(os.name == "nt", "POSIX permission bits; Windows has no such mode to keep")
class TestAtomicWriteKeepsAFilesMode(unittest.TestCase):

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def _mode(self, p):
        return stat.S_IMODE(os.stat(str(p)).st_mode)

    def _umask(self, mask):
        old = os.umask(mask)
        self.addCleanup(os.umask, old)

    def _file(self, name, mode):
        """An existing file at exactly `mode`. The control is the point: a fixture created under
        the umask of whoever runs the suite proves nothing until its mode has been read back."""
        p = self.dir / name
        p.write_text("old\n", encoding="utf-8")
        os.chmod(str(p), mode)
        self.assertEqual(self._mode(p), mode, "control: the fixture must really be %o" % mode)
        return p

    def _plain_new_file_mode(self):
        """What an ordinary creation gives under the CURRENT umask: the baseline for a new file."""
        probe = self.dir / "probe.tmp"
        with open(str(probe), "w"):
            pass
        m = self._mode(probe)
        probe.unlink()
        return m

    # --- an existing file keeps its permission bits ---------------------------------------------

    def test_an_existing_0644_file_keeps_0644(self):
        p = self._file("ledger.md", 0o644)
        mod.atomic_write(p, "new\n")
        self.assertEqual(p.read_text(encoding="utf-8"), "new\n", "control: the write happened")
        self.assertEqual(self._mode(p), 0o644)

    def test_an_existing_0664_file_keeps_0664(self):
        p = self._file("ledger.md", 0o664)
        mod.atomic_write(p, "new\n")
        self.assertEqual(p.read_text(encoding="utf-8"), "new\n", "control: the write happened")
        self.assertEqual(self._mode(p), 0o664)

    def test_control_an_existing_0600_file_stays_0600_and_is_not_widened(self):
        p = self._file("private.md", 0o600)
        mod.atomic_write(p, "new\n")
        self.assertEqual(self._mode(p), 0o600)

    def test_an_existing_mode_is_kept_whatever_the_umask(self):
        """The mode is the file's own; the umask of the run must not narrow it or widen it."""
        for mask in (0o022, 0o077):
            with self.subTest(umask="%03o" % mask):
                self._umask(mask)
                p = self._file("ledger-%03o.md" % mask, 0o664)
                mod.atomic_write(p, "new\n")
                self.assertEqual(self._mode(p), 0o664)

    # --- the temp file is no wider than the file it replaces, from its birth -------------------------

    def _spy_on_fsync(self):
        """Record the temp file's mode and group at the moment it holds the new text (the fsync
        comes after the write): that is the interval in which a too-wide temp file can be read."""
        seen = []
        real = os.fsync

        def spy(fd):
            st = os.fstat(fd)
            seen.append((stat.S_IMODE(st.st_mode), st.st_gid))
            return real(fd)

        patcher = mock.patch.object(os, "fsync", spy)
        patcher.start()
        self.addCleanup(patcher.stop)
        return seen

    def test_the_temp_file_is_never_wider_than_the_file_it_replaces_while_it_holds_the_new_text(self):
        """mkstemp made the temp file 0600 from birth. Created at 0666 & ~umask and narrowed after
        the write, a 0600 ledger under umask 022 sat world-readable, new text and all, until the
        chmod."""
        self._umask(0o022)
        for old_mode in (0o600, 0o640, 0o644):
            with self.subTest(old="%o" % old_mode):
                p = self._file("ledger-%o.md" % old_mode, old_mode)
                seen = self._spy_on_fsync()
                mod.atomic_write(p, "new\n")
                self.assertTrue(seen, "control: the text was synced")
                self.assertEqual([m & ~old_mode for m, _g in seen], [0] * len(seen),
                                 "the temp file was wider than %o: %s" % (old_mode, [oct(m) for m, _g in seen]))
                self.assertEqual(self._mode(p), old_mode, "and the result is still the old mode")

    def test_control_an_existing_read_only_file_is_still_rewritten_and_stays_read_only(self):
        """Born at the old mode, the temp file is 0444 from the start; the descriptor opened by the
        creating call must still be writable."""
        self._umask(0o022)
        p = self._file("frozen.md", 0o444)
        mod.atomic_write(p, "new\n")
        self.assertEqual(p.read_text(encoding="utf-8"), "new\n", "control: the write happened")
        self.assertEqual(self._mode(p), 0o444)

    # --- a new file gets what an ordinary creation gets ----------------------------------------

    def test_a_new_file_gets_what_the_umask_gives_under_022(self):
        self._umask(0o022)
        self.assertEqual(self._plain_new_file_mode(), 0o644, "control: this environment honours the umask")
        p = self.dir / "shard.md"
        mod.atomic_write(p, "new\n")
        self.assertEqual(self._mode(p), 0o644)

    def test_a_new_file_gets_what_the_umask_gives_under_002(self):
        self._umask(0o002)
        self.assertEqual(self._plain_new_file_mode(), 0o664, "control: this environment honours the umask")
        p = self.dir / "shard.md"
        mod.atomic_write(p, "new\n")
        self.assertEqual(self._mode(p), 0o664)

    def test_a_new_file_is_never_wider_than_the_umask_allows(self):
        self._umask(0o077)
        p = self.dir / "shard.md"
        mod.atomic_write(p, "new\n")
        self.assertEqual(self._mode(p), 0o600)

    # --- the verify script is executable, new or existing --------------------------------------

    def test_control_the_executable_flag_gives_0755_to_a_new_file(self):
        self._umask(0o022)
        p = self.dir / "shard.md.verify.sh"
        mod.atomic_write(p, "#!/bin/sh\n", executable=True)
        self.assertEqual(self._mode(p), 0o755)

    def test_control_the_executable_flag_gives_0755_to_an_existing_0644_file(self):
        p = self._file("shard.md.verify.sh", 0o644)
        mod.atomic_write(p, "#!/bin/sh\n", executable=True)
        self.assertEqual(self._mode(p), 0o755)

    # --- the group is kept where it can be ------------------------------------------------------

    def test_a_chown_that_fails_does_not_fail_the_write(self):
        """Best effort: a process that is not a member of the file's group cannot give it back, and
        must still write the file. The attempt is asserted too: a write that never tried would also
        'not fail'."""
        p = self._file("ledger.md", 0o664)
        attempts = []

        def refuse(path, uid, gid, *a, **k):
            attempts.append((uid, gid))
            raise PermissionError(1, "Operation not permitted")

        with mock.patch.object(os, "chown", refuse):
            mod.atomic_write(p, "new\n")
        self.assertEqual(p.read_text(encoding="utf-8"), "new\n")
        self.assertEqual(self._mode(p), 0o664, "and the mode is still kept")
        self.assertTrue(attempts, "the write must try to give the group back")
        self.assertEqual(attempts[0][0], -1, "the owner is left alone: only the group is restored")

    def test_the_group_of_an_existing_file_is_kept(self):
        if not (hasattr(os, "chown") and hasattr(os, "getegid")):
            self.skipTest("no os.chown on this platform")
        taken = (os.getegid(), os.stat(str(self.dir)).st_gid)
        other = [g for g in os.getgroups() if g not in taken]
        if not other:
            self.skipTest("this user has no group besides its primary one and the directory's")
        p = self._file("ledger.md", 0o664)
        try:
            os.chown(str(p), -1, other[0])
        except OSError as e:
            self.skipTest("cannot give the fixture a second group here: %s" % e)
        self.assertEqual(os.stat(str(p)).st_gid, other[0], "control: the fixture really has that group")
        mod.atomic_write(p, "new\n")
        self.assertEqual(os.stat(str(p)).st_gid, other[0])

    def test_the_temp_file_has_the_old_group_before_it_holds_the_new_text(self):
        """A file private to group G (0660) must not sit, with its new text, in the group a new file
        gets by default until a later chown."""
        if not (hasattr(os, "chown") and hasattr(os, "getegid")):
            self.skipTest("no os.chown on this platform")
        taken = (os.getegid(), os.stat(str(self.dir)).st_gid)
        other = [g for g in os.getgroups() if g not in taken]
        if not other:
            self.skipTest("this user has no group besides its primary one and the directory's")
        p = self._file("ledger.md", 0o660)
        try:
            os.chown(str(p), -1, other[0])
        except OSError as e:
            self.skipTest("cannot give the fixture a second group here: %s" % e)
        self.assertEqual(os.stat(str(p)).st_gid, other[0], "control: the fixture really has that group")
        seen = self._spy_on_fsync()
        mod.atomic_write(p, "new\n")
        self.assertTrue(seen, "control: the text was synced")
        self.assertEqual([g for _m, g in seen], [other[0]] * len(seen))

    # --- the replacement of mkstemp must keep what mkstemp guaranteed --------------------------

    def test_control_a_failed_write_leaves_the_file_and_no_temp_behind(self):
        p = self._file("ledger.md", 0o664)
        with self.assertRaises(TypeError):
            mod.atomic_write(p, b"bytes are not text")
        self.assertEqual(p.read_text(encoding="utf-8"), "old\n", "the target is untouched")
        self.assertEqual(self._mode(p), 0o664)
        self.assertEqual(sorted(x.name for x in self.dir.iterdir()), ["ledger.md"],
                         "and no .mtrim-*.tmp is left in the directory")

    def test_a_temp_name_that_is_already_taken_is_never_overwritten(self):
        """The temp file must be created exclusively. Force the first name the writer draws to be
        a file that already exists; it must be left intact and another name used. The drawn names
        come from os.urandom, patched here; the control asserts the collision was really presented."""
        taken = self.dir / ".mtrim-000000000000.tmp"
        taken.write_text("not yours\n", encoding="utf-8")
        draws = [b"\x00" * 6, b"\x00" * 6, b"\x01" * 6]
        calls = []

        def draw(n):
            calls.append(n)
            return draws[min(len(calls), len(draws)) - 1]

        p = self.dir / "shard.md"
        with mock.patch.object(os, "urandom", draw):
            mod.atomic_write(p, "new\n")
        self.assertGreaterEqual(len(calls), 2, "control: the first name was drawn, taken, and redrawn")
        self.assertEqual(taken.read_text(encoding="utf-8"), "not yours\n")
        self.assertEqual(p.read_text(encoding="utf-8"), "new\n")

    # --- end to end: the four writes of one trim ------------------------------------------------

    def test_a_trim_write_keeps_both_ledgers_modes_and_gives_new_files_the_umask(self):
        """The live file, the ledger entry, the shard and its proof are four callers of the same
        function. Trimming HANDOFFS.md writes all four: HANDOFFS.md itself, the entry in
        CHANGELOG.md, a new shard and a new proof script."""
        self._umask(0o022)
        with tempfile.TemporaryDirectory() as tmp:
            p = make_handoff_repo(tmp)
            for name in ("HANDOFFS.md", "CHANGELOG.md"):
                os.chmod(str(p / name), 0o664)
                self.assertEqual(self._mode(p / name), 0o664, "control: %s is group-writable" % name)
            self.assertEqual(sh(p, "git", "status", "--porcelain").stdout.strip(), "",
                             "control: a permission change other than the executable bit is not a git change")
            r = run_trim(p, "--file", "HANDOFFS.md", "--cut", "2", "--write", "--today", "2026-02-01")
            self.assertIn("[WROTE]", r.stdout, r.stdout)
            shard = sorted((p / "docs" / "archive").glob("HANDOFFS-through-*.md"))
            shard = [s for s in shard if not s.name.endswith(".verify.sh")]
            self.assertEqual(len(shard), 1, "control: one shard was written")
            self.assertEqual(self._mode(p / "HANDOFFS.md"), 0o664, "the live file keeps its mode")
            self.assertEqual(self._mode(p / "CHANGELOG.md"), 0o664, "the ledger keeps its mode")
            self.assertEqual(self._mode(shard[0]), 0o644, "a new shard gets 0666 & ~umask")
            self.assertEqual(self._mode(Path(str(shard[0]) + ".verify.sh")), 0o755, "the proof is executable")


# =============================================================================================
# A ledger kept out of git must be named as the cause (issue #100, finding 6).
#
# The trimmer reads git for three things about a ledger: the newest commit that recorded
# CHANGELOG.md (the P1 check), the ledger's size at each earlier archive (the SRF check) and, in the
# generated .verify.sh, the ledger as of HEAD. A project that keeps its ledgers out of git (listed
# in .gitignore, or taken out of the index) gets none of them, and the tool said nothing about git:
# `[CHECK] trigger FIRES`, then `[P1_NO_LEDGER] ... self-provision and reconcile`; or, for a ledger
# committed once and untracked since, no message at all and a proof that exits 1 with `absent from
# HEAD`.
#
# The fix WARNS and nothing more: the note is a finding with no exit status of its own, so every
# exit code in these tests is the one the tool already gave.
# =============================================================================================

class TestALedgerOutsideGitIsNamed(unittest.TestCase):

    def _leave_git(self, p, name, ignore=False, ever_committed=True):
        """Take `name` out of git the way a project does: out of the index, optionally into
        .gitignore. With `ever_committed` the commit that does it also touches CHANGELOG.md (while
        that is tracked), so P1 has nothing undocumented to refuse over; without it the only commit
        is rewritten so that no commit ever recorded `name`."""
        sh(p, "git", "rm", "-q", "--cached", name)
        if ignore:
            ig = p / ".gitignore"
            ig.write_text((ig.read_text(encoding="utf-8") if ig.exists() else "") + name + "\n",
                          encoding="utf-8")
            sh(p, "git", "add", ".gitignore")
        if ever_committed:
            if name != "CHANGELOG.md":
                cl = p / "CHANGELOG.md"
                cl.write_text(cl.read_text(encoding="utf-8") + "\n", encoding="utf-8")
                sh(p, "git", "add", "CHANGELOG.md")
            r = sh(p, "git", "commit", "-qm", "stop tracking " + name)
        else:
            r = sh(p, "git", "commit", "-q", "--allow-empty", "--amend", "-m", "seed")
        self.assertEqual(r.returncode, 0, r.stdout)

    @staticmethod
    def _notes(out):
        return [ln for ln in out.splitlines() if ln.startswith("  [LEDGER_NOT_IN_GIT]")]

    def test_a_tracked_ledger_gets_no_note(self):                       # control
        with tempfile.TemporaryDirectory() as tmp:
            p = make_repo(tmp)
            c = run_trim(p, "--file", "CHANGELOG.md", "--check")
            self.assertIn("trigger FIRES", c.stdout, "control: the note is not absent merely because "
                          "the trigger is quiet\n" + c.stdout)
            d = run_trim(p, "--file", "CHANGELOG.md")
            self.assertIn("[DRY_RUN]", d.stdout, d.stdout)
            for out in (c.stdout, d.stdout):
                self.assertEqual(self._notes(out), [], out)

    def test_a_ledger_no_commit_ever_recorded_is_named_and_its_refusal_is_unchanged(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = make_repo(tmp)
            self._leave_git(p, "CHANGELOG.md", ever_committed=False)
            c = run_trim(p, "--file", "CHANGELOG.md", "--check")
            self.assertEqual(c.returncode, 1, "--check keeps its exit status\n" + c.stdout)
            notes = self._notes(c.stdout)
            self.assertEqual(len(notes), 1, c.stdout)
            self.assertIn("CHANGELOG.md is not tracked and no commit has ever recorded it", notes[0])
            self.assertNotIn(".gitignore", notes[0])
            w = run_trim(p, "--file", "CHANGELOG.md")
            self.assertEqual(w.returncode, 2, w.stdout)
            self.assertIn("[P1_NO_LEDGER]", w.stdout)
            self.assertIn("self-provision and reconcile before trimming", w.stdout,
                          "control: for a ledger that is merely uncommitted the old advice is right")
            self.assertEqual(len(self._notes(w.stdout)), 1, "the refusal comes with the cause\n" + w.stdout)

    def test_an_ignored_ledger_names_gitignore_and_the_refusal_stops_advising_self_provision(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = make_repo(tmp)
            self._leave_git(p, "CHANGELOG.md", ignore=True, ever_committed=False)
            c = run_trim(p, "--file", "CHANGELOG.md", "--check")
            self.assertEqual(c.returncode, 1, c.stdout)
            notes = self._notes(c.stdout)
            self.assertEqual(len(notes), 1, c.stdout)
            self.assertIn("CHANGELOG.md is listed in .gitignore and is not tracked", notes[0])
            w = run_trim(p, "--file", "CHANGELOG.md")
            self.assertEqual(w.returncode, 2, w.stdout)
            refusal = [ln for ln in w.stdout.splitlines() if ln.startswith("  [P1_NO_LEDGER]")]
            self.assertEqual(len(refusal), 1, w.stdout)
            self.assertIn(".gitignore", refusal[0])
            self.assertIn("git add -f CHANGELOG.md", refusal[0])
            self.assertNotIn("self-provision", refusal[0])

    def test_a_ledger_committed_once_and_untracked_since_is_named_and_not_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = make_repo(tmp)
            self._leave_git(p, "CHANGELOG.md")
            sha = sh(p, "git", "log", "-1", "--format=%H", "--", "CHANGELOG.md").stdout.strip()
            c = run_trim(p, "--file", "CHANGELOG.md", "--check")
            self.assertEqual(c.returncode, 1, c.stdout)
            notes = self._notes(c.stdout)
            self.assertEqual(len(notes), 1, c.stdout)
            self.assertIn("CHANGELOG.md is no longer tracked", notes[0])
            self.assertIn(sha[:7], notes[0], "it names the last commit that touched the ledger")
            self.assertNotIn(".gitignore", notes[0])
            d = run_trim(p, "--file", "CHANGELOG.md")
            self.assertEqual(d.returncode, 0, "warn only: the exit status is what it was\n" + d.stdout)
            self.assertIn("[DRY_RUN]", d.stdout)
            self.assertEqual(len(self._notes(d.stdout)), 1, d.stdout)

    def test_a_ledger_committed_once_and_then_ignored_names_gitignore(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = make_repo(tmp)
            self._leave_git(p, "CHANGELOG.md", ignore=True)
            c = run_trim(p, "--file", "CHANGELOG.md", "--check")
            self.assertEqual(c.returncode, 1, c.stdout)
            notes = self._notes(c.stdout)
            self.assertEqual(len(notes), 1, c.stdout)
            self.assertIn("CHANGELOG.md is listed in .gitignore and is not tracked", notes[0])
            d = run_trim(p, "--file", "CHANGELOG.md")
            self.assertEqual(d.returncode, 0, d.stdout)
            self.assertIn("[DRY_RUN]", d.stdout)

    def test_the_trimmed_file_alone_is_named_when_changelog_is_tracked(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = make_handoff_repo(tmp)
            self._leave_git(p, "HANDOFFS.md", ignore=True)
            c = run_trim(p, "--file", "HANDOFFS.md", "--check")
            self.assertEqual(c.returncode, 1, c.stdout)
            notes = self._notes(c.stdout)
            self.assertEqual(len(notes), 1, c.stdout)
            self.assertTrue(notes[0].startswith("  [LEDGER_NOT_IN_GIT] HANDOFFS.md is listed in .gitignore"),
                            notes[0])
            d = run_trim(p, "--file", "HANDOFFS.md")
            self.assertEqual(d.returncode, 0, d.stdout)
            self.assertIn("[DRY_RUN]", d.stdout)

    def test_both_the_trimmed_file_and_changelog_are_named_when_both_are_out_of_git(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = make_handoff_repo(tmp)
            self._leave_git(p, "HANDOFFS.md", ignore=True)
            self._leave_git(p, "CHANGELOG.md", ignore=True)
            c = run_trim(p, "--file", "HANDOFFS.md", "--check")
            notes = self._notes(c.stdout)
            self.assertEqual(len(notes), 2, c.stdout)
            self.assertIn("HANDOFFS.md", notes[0])
            self.assertIn("CHANGELOG.md", notes[1])
            self.assertIn("absent from HEAD", notes[0], "the trimmed file's note speaks of the proof")
            self.assertNotIn("absent from HEAD", notes[1], "CHANGELOG.md is not what the proof reads here")
            self.assertIn("P1 check", notes[1], "CHANGELOG.md's note speaks of the P1 check")

    def test_an_absent_changelog_is_not_called_untracked(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = make_handoff_repo(tmp)
            sh(p, "git", "rm", "-q", "CHANGELOG.md")
            self.assertEqual(sh(p, "git", "commit", "-qm", "remove the ledger").returncode, 0)
            self.assertFalse((p / "CHANGELOG.md").exists(), "control: there is no CHANGELOG.md")
            c = run_trim(p, "--file", "HANDOFFS.md", "--check")
            self.assertEqual(c.returncode, 1, c.stdout)
            self.assertEqual(self._notes(c.stdout), [], c.stdout)

    def test_no_note_when_no_trim_could_happen_and_one_when_a_cut_is_asked_for(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = make_repo(tmp, n_records=3, body=200)
            self._leave_git(p, "CHANGELOG.md")
            c = run_trim(p, "--file", "CHANGELOG.md", "--check")
            self.assertEqual(c.returncode, 0, c.stdout)
            self.assertIn("does not fire", c.stdout)
            d = run_trim(p, "--file", "CHANGELOG.md")
            self.assertIn("[NOTHING_TO_DO]", d.stdout, d.stdout)
            for out in (c.stdout, d.stdout):
                self.assertEqual(self._notes(out), [], out)
            e = run_trim(p, "--file", "CHANGELOG.md", "--cut", "1")
            self.assertEqual(len(self._notes(e.stdout)), 1, "a cut was asked for\n" + e.stdout)

    def test_the_write_is_not_refused_for_a_ledger_that_was_committed_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = make_repo(tmp)
            self._leave_git(p, "CHANGELOG.md", ignore=True)
            w = run_trim(p, "--file", "CHANGELOG.md", "--write", "--today", "2026-02-01")
            self.assertEqual(w.returncode, 0, w.stdout)
            self.assertIn("[WROTE]", w.stdout)
            self.assertEqual(len(self._notes(w.stdout)), 1, w.stdout)

    def _trim_and_commit(self, p):
        w = run_trim(p, "--file", "CHANGELOG.md", "--write", "--today", "2026-02-01")
        self.assertIn("[WROTE]", w.stdout, w.stdout)
        sh(p, "git", "add", "-A")
        self.assertEqual(sh(p, "git", "commit", "-qm", "trim").returncode, 0)
        return sorted((p / "docs" / "archive").glob("CHANGELOG-through-*.verify.sh"))

    def test_the_proof_the_note_warns_about_does_fail(self):
        for in_git in (True, False):
            with self.subTest(in_git=in_git), tempfile.TemporaryDirectory() as tmp:
                p = make_repo(tmp)
                if not in_git:
                    self._leave_git(p, "CHANGELOG.md", ignore=True)
                proofs = self._trim_and_commit(p)
                self.assertEqual(len(proofs), 1, "control: one proof was written")
                r = subprocess.run(["bash", str(proofs[0])], cwd=str(p), stdout=subprocess.PIPE,
                                   stderr=subprocess.STDOUT, text=True)
                if in_git:
                    self.assertEqual(r.returncode, 0, "control: the same trim in git proves out\n" + r.stdout)
                else:
                    self.assertNotEqual(r.returncode, 0, r.stdout)
                    self.assertIn("absent from", r.stdout)

    def test_the_size_ratio_check_cannot_weigh_an_archive_made_outside_git(self):
        for in_git in (True, False):
            with self.subTest(in_git=in_git), tempfile.TemporaryDirectory() as tmp:
                p = make_repo(tmp)
                if not in_git:
                    self._leave_git(p, "CHANGELOG.md", ignore=True)
                self._trim_and_commit(p)
                c = run_trim(p, "--file", "CHANGELOG.md", "--check")
                if in_git:
                    self.assertIn("[SRF] SRF", c.stdout, "control: the archive counts\n" + c.stdout)
                    self.assertNotIn("SRF_UNDEFINED", c.stdout)
                else:
                    self.assertIn("[SRF_UNDEFINED]", c.stdout, c.stdout)


class TestEndToEnd(unittest.TestCase):

    def test_dry_run_is_the_default_and_writes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = make_repo(tmp)
            r = run_trim(p, "--file", "CHANGELOG.md", "--today", "2026-02-01")
            self.assertIn("[DRY_RUN]", r.stdout)
            self.assertEqual(sh(p, "git", "status", "--porcelain").stdout.strip(), "",
                             "a dry run must leave the tree untouched")

    def test_write_produces_a_shard_a_proof_and_an_uncommitted_tree(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = make_repo(tmp)
            r = run_trim(p, "--file", "CHANGELOG.md", "--write", "--today", "2026-02-01")
            for code in ("[L1_OK]", "[L2_OK]", "[L3_OK]", "[P1A_OK]", "[WROTE]"):
                self.assertIn(code, r.stdout, r.stdout)
            shards = sorted((p / "docs" / "archive").glob("CHANGELOG-through-*.md"))
            self.assertEqual(len(shards), 1)
            self.assertTrue((p / (str(shards[0].relative_to(p)) + ".verify.sh")).is_file())
            self.assertEqual(sh(p, "git", "log", "--oneline").stdout.count("\n"), 1,
                             "the trimmer must never commit")

    def test_the_generated_proof_passes_before_and_after_the_commit(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = make_repo(tmp)
            run_trim(p, "--file", "CHANGELOG.md", "--write", "--today", "2026-02-01")
            v = sorted((p / "docs" / "archive").glob("*.verify.sh"))[0]
            pre = sh(p, "bash", str(v))
            self.assertIn("OK: L1, L2/front-matter, L3 hold", pre.stdout, pre.stdout)
            sh(p, "git", "add", "-A")
            sh(p, "git", "commit", "-qm", "trim")
            post = sh(p, "bash", str(v))
            self.assertIn("OK: L1, L2/front-matter, L3 hold", post.stdout, post.stdout)
            self.assertIn("the trim commit", post.stdout)

    def test_the_proof_goes_RED_when_the_shard_is_tampered_with(self):
        """The tamper must land on a record that is ACTUALLY IN THE SHARD. The first draft of this
        test edited 'entry 0' — which is newest-on-top and therefore RETAINED, so the edit was a
        no-op and the proof passed for the right reason on the wrong file. Hence the control."""
        with tempfile.TemporaryDirectory() as tmp:
            p = make_repo(tmp)
            run_trim(p, "--file", "CHANGELOG.md", "--write", "--today", "2026-02-01")
            shard = sorted((p / "docs" / "archive").glob("CHANGELOG-through-*.md"))[0]
            before = shard.read_text(encoding="utf-8")
            victim = re.search(r"(?m)^### .*\[ad hoc\] (entry \d+)$", before)
            self.assertIsNotNone(victim, "control: the shard must contain a real record heading")
            after = before.replace(victim.group(1), victim.group(1) + " TAMPERED", 1)
            self.assertNotEqual(after, before, "control: the tamper must actually change the shard")
            shard.write_text(after, encoding="utf-8")
            v = sh(p, "bash", str(shard) + ".verify.sh")
            self.assertIn("FAIL:", v.stdout, v.stdout)
            self.assertNotEqual(v.returncode, 0)

    def test_the_proof_goes_RED_when_the_live_file_loses_a_retained_record(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = make_repo(tmp)
            run_trim(p, "--file", "CHANGELOG.md", "--write", "--today", "2026-02-01")
            live = p / "CHANGELOG.md"
            text = live.read_text(encoding="utf-8")
            heads = re.findall(r"(?m)^### .*$", text)
            self.assertGreater(len(heads), 2, "control: there must be a retained record to drop")
            start = text.index(heads[-1])
            live.write_text(text[:start], encoding="utf-8")
            v = sh(p, "bash", str(sorted((p / "docs" / "archive").glob("*.verify.sh"))[0]))
            self.assertIn("FAIL:", v.stdout, v.stdout)

    def test_P1_refuses_when_the_undocumented_set_is_non_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = make_repo(tmp)
            (p / "src.txt").write_text("unrecorded action\n", encoding="utf-8")
            sh(p, "git", "add", "-A")
            sh(p, "git", "commit", "-qm", "an action with no ledger entry")
            r = run_trim(p, "--file", "CHANGELOG.md", "--write", "--today", "2026-02-01")
            self.assertIn("[P1_UNDOCUMENTED]", r.stdout)
            self.assertNotIn("[WROTE]", r.stdout)
            self.assertEqual(sh(p, "git", "status", "--porcelain").stdout.strip(), "")

    def test_P1a_keeps_the_trim_from_hiding_itself(self):
        """After a trim commit the ledger frontier IS that commit, so the undocumented set is
        empty ONLY because the trim recorded itself. Without the entry the trim's first act would
        be to advance the frontier past unrecorded history."""
        with tempfile.TemporaryDirectory() as tmp:
            p = make_repo(tmp)
            run_trim(p, "--file", "CHANGELOG.md", "--write", "--today", "2026-02-01")
            text = (p / "CHANGELOG.md").read_text(encoding="utf-8")
            self.assertIn("[ad hoc] Ledger trim:", text)
            self.assertEqual(len(re.findall(r"(?m)^### .*Ledger trim:", text)), 1)

    def test_P1a_fires_when_the_ledger_did_NOT_gain_exactly_one_entry(self):
        """Drives the post-condition RED directly. Without this the whole check can be deleted and
        the suite stays green — which is exactly what the mutation harness found."""
        with tempfile.TemporaryDirectory() as tmp:
            p = make_repo(tmp, n_records=3, body=10)
            ledger = p / "CHANGELOG.md"
            actual = len(records_of(ledger.read_text(encoding="utf-8"), CL))
            self.assertEqual(actual, 3, "control: the fixture ledger must hold 3 records")

            ok_r = mod.Result("x")
            self.assertTrue(mod.check_P1a(ledger, CL, actual - 1, ok_r),
                            "expected == actual-1 means exactly one entry was gained")
            self.assertIn("P1A_OK", ok_r.codes)

            bad_r = mod.Result("x")
            self.assertFalse(mod.check_P1a(ledger, CL, actual, bad_r),
                             "no entry gained must be caught")
            self.assertIn("P1A_LEDGER_ENTRY", bad_r.codes)
            self.assertEqual(bad_r.exit, 2)

            two_r = mod.Result("x")
            self.assertFalse(mod.check_P1a(ledger, CL, actual - 2, two_r),
                             "TWO entries gained must also be caught, not just zero")
            self.assertIn("P1A_LEDGER_ENTRY", two_r.codes)

    # --- BL-41: the shard name is not injective, so a collision must be RESOLVED, not refused ----
    #
    # The name is a function of a RECORD DATE; the cut is POSITIONAL. Distinct cuts therefore map
    # to one name, and the write-once refusal then has no escape: `--cut <date>` cannot break the
    # tie because that date both selects the records AND becomes the key. On the live HANDOFFS.md
    # every admissible cut yielded `HANDOFFS-through-2026-08-17.md`, so the tool's own advice —
    # "Disambiguate with --cut" — had no solution and the ledger sat over its ceiling (BL-41).
    #
    # What must NOT change: no run may ever overwrite an earlier shard or an earlier proof. That
    # is the invariant the refusal was protecting, and every test below still asserts it.

    def test_FIXTURE_the_derived_shard_name_really_is_taken_before_the_second_cut(self):
        """Fixture control. Asserts the COLLISION EXISTS before anything asserts what happens to
        it — a green disambiguation test proves nothing if the second cut never collided."""
        with tempfile.TemporaryDirectory() as tmp:
            p = make_repo(tmp)
            run_trim(p, "--file", "CHANGELOG.md", "--write", "--today", "2026-02-01")
            sh(p, "git", "add", "-A")
            sh(p, "git", "commit", "-qm", "trim")
            shards = sorted((p / "docs" / "archive").glob("CHANGELOG-through-*.md"))
            self.assertEqual(len(shards), 1, "fixture must start from exactly one shard")
            key = shards[0].name[len("CHANGELOG-through-"):-3]
            self.assertTrue(shards[0].exists())
            # The precondition, stated as an assertion rather than assumed by the next test.
            self.assertTrue((p / "docs" / "archive" / ("CHANGELOG-through-%s.md" % key)).exists(),
                            "the name the next cut will derive must already be taken")

    def test_a_colliding_shard_name_is_disambiguated_and_the_earlier_shard_is_untouched(self):
        """BL-41's fix. The earlier shard's BYTES are the invariant; the refusal was only one way
        of protecting them, and it protected them by making the tool unusable."""
        with tempfile.TemporaryDirectory() as tmp:
            p = make_repo(tmp)
            run_trim(p, "--file", "CHANGELOG.md", "--write", "--today", "2026-02-01")
            sh(p, "git", "add", "-A")
            sh(p, "git", "commit", "-qm", "trim")
            first = sorted((p / "docs" / "archive").glob("CHANGELOG-through-*.md"))[0]
            key = first.name[len("CHANGELOG-through-"):-3]
            before = first.read_bytes()

            r = run_trim(p, "--file", "CHANGELOG.md", "--cut", key, "--write", "--today", "2026-02-02")

            self.assertIn("SHARD_NAME_DISAMBIGUATED", r.stdout, r.stdout)
            self.assertNotIn("[SHARD_EXISTS]", r.stdout, r.stdout)
            self.assertEqual(first.read_bytes(), before,
                             "the earlier shard must be byte-identical after the second trim")
            second = p / "docs" / "archive" / ("CHANGELOG-through-%s-2.md" % key)
            self.assertTrue(second.exists(), "the disambiguated shard must be written")

    def test_the_disambiguated_shard_holds_THIS_cut_s_records_not_a_copy_of_the_first(self):
        """A disambiguation that wrote an empty file, or re-wrote the first shard's contents under
        a free name, would pass the byte-identity test above. Assert the CONTENT moved."""
        with tempfile.TemporaryDirectory() as tmp:
            p = make_repo(tmp)
            run_trim(p, "--file", "CHANGELOG.md", "--write", "--today", "2026-02-01")
            sh(p, "git", "add", "-A")
            sh(p, "git", "commit", "-qm", "trim")
            first = sorted((p / "docs" / "archive").glob("CHANGELOG-through-*.md"))[0]
            key = first.name[len("CHANGELOG-through-"):-3]
            live_before = (p / "CHANGELOG.md").read_text(encoding="utf-8")
            spec = mod.LEDGERS["CHANGELOG.md"]
            moved_out = records_of(live_before, spec)

            run_trim(p, "--file", "CHANGELOG.md", "--cut", key, "--write", "--today", "2026-02-02")

            second = p / "docs" / "archive" / ("CHANGELOG-through-%s-2.md" % key)
            live_after = (p / "CHANGELOG.md").read_text(encoding="utf-8")
            kept = records_of(live_after, spec)
            self.assertTrue(kept, "the live file must still hold records")
            self.assertLess(len(kept), len(moved_out), "the second cut must actually archive")
            shard_text = second.read_text(encoding="utf-8")
            # The oldest record of the PREVIOUS live file is the one this cut moved.
            oldest = mod.transform_record(moved_out[-1])
            self.assertIn(oldest.strip()[:200], shard_text,
                          "the disambiguated shard must contain the records THIS cut archived")
            self.assertNotIn(first.read_text(encoding="utf-8")[:200], shard_text,
                             "it must not be a copy of the earlier shard")

    def test_a_stray_proof_with_no_shard_is_also_never_clobbered(self):
        """The shard and its .verify.sh are written as a pair; an interrupted run can leave the
        proof behind without its shard. Checking only the SHARD would then silently overwrite a
        frozen proof — the same corruption the write-once rule exists to exclude, one file over."""
        with tempfile.TemporaryDirectory() as tmp:
            p = make_repo(tmp)
            r0 = run_trim(p, "--file", "CHANGELOG.md", "--today", "2026-02-01")
            m = re.search(r"docs/archive/(CHANGELOG-through-[0-9-]+)\.md", r0.stdout)
            self.assertIsNotNone(m, r0.stdout)
            stray = p / "docs" / "archive" / (m.group(1) + ".md.verify.sh")
            stray.write_text("#!/usr/bin/env bash\n# frozen proof, no shard\n", encoding="utf-8")
            keep = stray.read_bytes()

            r = run_trim(p, "--file", "CHANGELOG.md", "--write", "--today", "2026-02-01")

            self.assertEqual(stray.read_bytes(), keep,
                             "an existing .verify.sh must never be overwritten")
            self.assertIn("SHARD_NAME_DISAMBIGUATED", r.stdout, r.stdout)

    def test_NARROWED_shard_only_collision_check_passes_the_shard_case_and_loses_the_proof(self):
        """The plausible weaker implementation: disambiguate on the SHARD path alone. It resolves
        an ordinary collision (so it passes the two tests above) and silently clobbers the stray
        proof — which is why the real check quantifies over BOTH names."""
        def narrowed_taken(shard_path):
            return shard_path.exists()

        with tempfile.TemporaryDirectory() as tmp:
            p = make_repo(tmp)
            r0 = run_trim(p, "--file", "CHANGELOG.md", "--today", "2026-02-01")
            m = re.search(r"docs/archive/(CHANGELOG-through-[0-9-]+)\.md", r0.stdout)
            base = p / "docs" / "archive" / (m.group(1) + ".md")
            stray = p / "docs" / "archive" / (m.group(1) + ".md.verify.sh")
            stray.write_text("frozen\n", encoding="utf-8")

            self.assertFalse(narrowed_taken(base),
                             "the narrowed check sees the name as FREE — and would write over "
                             "the stray proof")
            self.assertTrue(mod.shard_name_taken(base),
                            "the full-strength check must see the pair as taken")

    def test_disambiguation_is_bounded_and_still_REFUSES_at_the_bound(self):
        """Write-once is retained, not removed. Past the bound the tool refuses exactly as before,
        so the protection has a floor rather than an unbounded rename loop."""
        with tempfile.TemporaryDirectory() as tmp:
            p = make_repo(tmp)
            r0 = run_trim(p, "--file", "CHANGELOG.md", "--today", "2026-02-01")
            m = re.search(r"docs/archive/(CHANGELOG-through-[0-9-]+)\.md", r0.stdout)
            stem = m.group(1)
            adir = p / "docs" / "archive"
            (adir / (stem + ".md")).write_text("taken\n", encoding="utf-8")
            for i in range(2, mod.SHARD_SUFFIX_MAX + 1):
                (adir / ("%s-%d.md" % (stem, i))).write_text("taken\n", encoding="utf-8")

            r = run_trim(p, "--file", "CHANGELOG.md", "--write", "--today", "2026-02-01")

            self.assertIn("[SHARD_EXISTS]", r.stdout, r.stdout)
            self.assertEqual((adir / (stem + ".md")).read_text(encoding="utf-8"), "taken\n",
                             "the refusal must still leave every existing shard untouched")

    def test_the_bound_refusal_is_FATAL_and_not_merely_reported(self):
        """THE ONE PLACE THIS FILE ASSERTS ON EXIT STATUS, AND THE DEPARTURE IS DELIBERATE.

        The header rule — assert on named findings, never on the exit code — exists so that adding
        a check cannot silently re-label an UNRELATED assertion. This assertion is not unrelated:
        its whole subject is the SEVERITY of one named finding. Dropping `exit_code=2` from the
        bound refusal changes nothing a finding-only test can see (the function returns before the
        write either way, so the shard is still untouched), and a scripted caller would read the
        refusal as success. That mutant survived a 9-mutant round with every finding asserted.

        It can still pass for the wrong reason if some future check exits 2 on this fixture, so it
        asserts the finding AND the status together, and names the pair here so a reader can tell.
        """
        with tempfile.TemporaryDirectory() as tmp:
            p = make_repo(tmp)
            r0 = run_trim(p, "--file", "CHANGELOG.md", "--today", "2026-02-01")
            m = re.search(r"docs/archive/(CHANGELOG-through-[0-9-]+)\.md", r0.stdout)
            stem = m.group(1)
            adir = p / "docs" / "archive"
            (adir / (stem + ".md")).write_text("taken\n", encoding="utf-8")
            for i in range(2, mod.SHARD_SUFFIX_MAX + 1):
                (adir / ("%s-%d.md" % (stem, i))).write_text("taken\n", encoding="utf-8")

            r = run_trim(p, "--file", "CHANGELOG.md", "--write", "--today", "2026-02-01")

            self.assertIn("[SHARD_EXISTS]", r.stdout, r.stdout)
            self.assertNotEqual(r.returncode, 0,
                                "a refusal a caller cannot detect is not a refusal")

    def test_a_free_name_is_used_verbatim_and_reports_no_disambiguation(self):
        """Negative control: always-suffixing would pass every test above. The plain name must
        still be the name when nothing is in the way."""
        with tempfile.TemporaryDirectory() as tmp:
            p = make_repo(tmp)
            r = run_trim(p, "--file", "CHANGELOG.md", "--write", "--today", "2026-02-01")
            self.assertNotIn("SHARD_NAME_DISAMBIGUATED", r.stdout, r.stdout)
            shards = sorted((p / "docs" / "archive").glob("CHANGELOG-through-*.md"))
            self.assertEqual(len(shards), 1, r.stdout)
            self.assertNotIn("-2.md", shards[0].name, "an unforced suffix is a bug")

    def test_srf_abstains_out_loud_before_a_first_archive(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = make_repo(tmp)
            r = run_trim(p, "--file", "CHANGELOG.md", "--check")
            self.assertIn("[SRF_UNDEFINED]", r.stdout)
            self.assertNotIn("[SRF_RED]", r.stdout, "abstention must not block")

    def test_check_never_writes_even_with_write(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = make_repo(tmp)
            r = run_trim(p, "--file", "CHANGELOG.md", "--check", "--write")
            self.assertIn("[CHECK]", r.stdout)
            self.assertNotIn("[WROTE]", r.stdout)
            self.assertEqual(sh(p, "git", "status", "--porcelain").stdout.strip(), "")

    def test_batched_write_is_a_usage_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = make_repo(tmp)
            r = run_trim(p, "--file", "CHANGELOG.md", "--file", "HANDOFFS.md", "--write")
            self.assertEqual(r.returncode, 3)
            self.assertIn("one --file per --write", r.stdout)

    def test_an_unconfigured_file_gets_no_generic_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = make_repo(tmp)
            (p / "NOTES.md").write_text("### 2026-01-01 · [ad hoc] x\n\nbody\n", encoding="utf-8")
            r = run_trim(p, "--file", "NOTES.md")
            self.assertIn("[NO_CONFIG]", r.stdout)
            self.assertEqual(r.returncode, 3)

    def test_srf_red_refuses_and_force_overrides(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = make_repo(tmp)
            run_trim(p, "--file", "CHANGELOG.md", "--write", "--today", "2026-02-01")
            sh(p, "git", "add", "-A")
            sh(p, "git", "commit", "-qm", "trim")
            # Grow the file back past its pre-archive size -> SRF >= 1.00.
            pre = int(sh(p, "git", "cat-file", "-s",
                         sh(p, "git", "rev-parse", "HEAD^:CHANGELOG.md").stdout.strip()).stdout)
            text = (p / "CHANGELOG.md").read_text(encoding="utf-8")
            grow = "".join("### 2026-03-%02d · [ad hoc] new %d\n\n%s\n\n" % (i % 28 + 1, i, "y" * 3000)
                           for i in range(40))
            idx = text.index("### ")
            (p / "CHANGELOG.md").write_text(text[:idx] + grow + text[idx:], encoding="utf-8")
            sh(p, "git", "add", "-A")
            sh(p, "git", "commit", "-qm", "growth recorded")
            self.assertGreater((p / "CHANGELOG.md").stat().st_size, pre,
                               "control: the file must really be back past its pre-archive size")
            r = run_trim(p, "--file", "CHANGELOG.md", "--write", "--today", "2026-04-01")
            self.assertIn("[SRF_RED]", r.stdout, r.stdout)
            self.assertNotIn("[WROTE]", r.stdout)
            r2 = run_trim(p, "--file", "CHANGELOG.md", "--write", "--force", "--today", "2026-04-01")
            self.assertIn("[WROTE]", r2.stdout, r2.stdout)


# =============================================================================================
# BL-27 — the GENERATED .verify.sh has two false-positive triggers on HANDOFFS.md that the
# internal --check/--write assertions do not share (they have assert_L2's declared-field-reversal
# exception; the standalone script did not). Reproduced against a real end-to-end HANDOFFS.md trim
# through the actual subprocess, not just the internal assert_L2 unit — the defect lives entirely
# in the generated shell/python text, not in the tool's own in-memory checks.
# =============================================================================================

class TestVerifyShHandoffFalsePositives(unittest.TestCase):

    def test_regenerated_front_matter_field_no_longer_false_fails_verify_sh(self):
        """Fix 1. The trim's own regenerated receipt-count line changes on every archive by
        construction — the standalone proof must not read that as data loss."""
        with tempfile.TemporaryDirectory() as tmp:
            p = make_handoff_repo(tmp)
            r = run_trim(p, "--file", "HANDOFFS.md", "--cut", "2", "--write", "--today", "2026-02-01")
            self.assertIn("[WROTE]", r.stdout, r.stdout)
            live = (p / "HANDOFFS.md").read_text(encoding="utf-8")
            self.assertIn("This file currently holds **2**", live,
                         "control: the regenerated field must actually have changed")
            shard = sorted((p / "docs" / "archive").glob("HANDOFFS-through-*.md"))[0]
            v = sh(p, "bash", str(shard) + ".verify.sh")
            self.assertIn("OK: L1, L2/front-matter, L3 hold", v.stdout, v.stdout)
            self.assertEqual(v.returncode, 0)

    def test_an_undeclared_front_matter_edit_still_fails_L2_even_with_the_field_regenerated(self):
        """NARROWED control for fix 1 — the exemption must not become a blanket permit. An edit
        OUTSIDE the declared field's own parens, alongside a real regenerated-field change, must
        still be caught: the same shape as `test_a_regenerated_field_does_not_license_an_edit_elsewhere`,
        but through the actual generated script rather than the internal assert_L2 unit.

        The tamper must be a full-line REPLACEMENT, not an append — the "missing" check compares
        by substring (`ln not in afront`), so a tamper that merely appends to a line leaves the
        original text intact as a substring of the edited one and is invisible to it. That gap is
        real and pre-existing (open as its own finding, not this session's to fix), but a control
        built on it would pass for the wrong reason — masked by the very regen-field false-positive
        this test exists to prove is no longer masking anything.
        """
        with tempfile.TemporaryDirectory() as tmp:
            p = make_handoff_repo(tmp)
            run_trim(p, "--file", "HANDOFFS.md", "--cut", "2", "--write", "--today", "2026-02-01")
            live = p / "HANDOFFS.md"
            text = live.read_text(encoding="utf-8")
            before = text
            text = text.replace("# Handoff Receipts", "# TAMPERED", 1)
            self.assertNotEqual(text, before, "control: the tamper must actually change the file")
            self.assertNotIn("# Handoff Receipts", text,
                             "control: the tamper must be a full replacement, not an append -- the "
                             "old text surviving as a substring of the new line would defeat the "
                             "'missing' check's own (pre-existing, unrelated) substring comparison")
            live.write_text(text, encoding="utf-8")
            shard = sorted((p / "docs" / "archive").glob("HANDOFFS-through-*.md"))[0]
            v = sh(p, "bash", str(shard) + ".verify.sh")
            self.assertIn("FAIL:", v.stdout, v.stdout)
            self.assertIn("L2 FRONT MATTER", v.stdout, v.stdout)
            self.assertNotEqual(v.returncode, 0)

    def test_frontier_record_edit_bundled_into_trim_commit_still_fails_but_is_labelled(self):
        """Fix 2. This repo's own established practice (S61/S63/S64): a session's frontier receipt
        is finalized (status: pending -> complete) in the SAME commit as the archive write. The
        standalone script re-run later must still FAIL (a real loss can have this exact shape) —
        but must now also print a NOTE naming the known pattern, so a reader does not mistake a
        legitimate bundled edit for an unqualified loss."""
        with tempfile.TemporaryDirectory() as tmp:
            p = make_handoff_repo(tmp)
            run_trim(p, "--file", "HANDOFFS.md", "--cut", "2", "--write", "--today", "2026-02-01")
            live = p / "HANDOFFS.md"
            text = live.read_text(encoding="utf-8")
            before = text
            # Record 0 (S0, the newest/frontier — file position 0 is topmost/newest, though dates
            # descend with i) — simulate its own close-out finalize, bundled into the trim commit.
            self.assertIn("session: S0", text, "control: the frontier record must be S0")
            text = text.replace("status: complete\nactive_task: x",
                                "status: complete\nactive_task: x (finalized)", 1)
            self.assertNotEqual(text, before, "control: the tamper must actually change record 0")
            live.write_text(text, encoding="utf-8")
            sh(p, "git", "add", "-A")
            sh(p, "git", "commit", "-qm", "trim + frontier finalize, bundled")
            shard = sorted((p / "docs" / "archive").glob("HANDOFFS-through-*.md"))[0]
            v = sh(p, "bash", str(shard) + ".verify.sh")
            self.assertIn("FAIL:", v.stdout, v.stdout)
            self.assertIn("NOTE:", v.stdout, v.stdout)
            self.assertIn("BL-27", v.stdout, v.stdout)
            self.assertNotEqual(v.returncode, 0, "a bundled edit must still FAIL, never pass silently")

    def test_a_non_frontier_record_edit_bundled_into_trim_commit_gets_no_such_label(self):
        """NARROWED control for fix 2 — the label must not spread to a record that is not the
        frontier. Editing the OTHER retained record (position 1, not 0) is real, uncovered data
        alteration and must fail with no reassuring NOTE."""
        with tempfile.TemporaryDirectory() as tmp:
            p = make_handoff_repo(tmp)
            run_trim(p, "--file", "HANDOFFS.md", "--cut", "2", "--write", "--today", "2026-02-01")
            live = p / "HANDOFFS.md"
            text = live.read_text(encoding="utf-8")
            before = text
            self.assertIn("session: S1", text, "control: the second retained record must be S1")
            text = text.replace("session: S1\n", "session: S1-TAMPERED\n", 1)
            self.assertNotEqual(text, before, "control: the tamper must actually change record 1")
            live.write_text(text, encoding="utf-8")
            sh(p, "git", "add", "-A")
            sh(p, "git", "commit", "-qm", "trim + an edit to the wrong record, bundled")
            shard = sorted((p / "docs" / "archive").glob("HANDOFFS-through-*.md"))[0]
            v = sh(p, "bash", str(shard) + ".verify.sh")
            self.assertIn("FAIL:", v.stdout, v.stdout)
            self.assertNotIn("NOTE:", v.stdout, v.stdout)
            self.assertNotEqual(v.returncode, 0)


# =============================================================================================
# BL-28 — the GENERATED .verify.sh's L2 "missing front-matter line" check is a substring test
# (`ln not in afront`), not exact-line-set membership. `afront` is the whole front-matter TEXT, so
# `in` is substring containment: an APPEND-style edit that keeps the original line as a literal
# prefix of the new one leaves the old text intact as a substring and the check reports no loss.
# Raised 2026-08-10 (S65) while building BL-27's own narrowed control — that control (above,
# `test_an_undeclared_front_matter_edit_still_fails_L2_even_with_the_field_regenerated`) had to use
# a full-line REPLACEMENT tamper specifically because an append would have been invisible to this
# defect and masked what that test was proving. This is the sibling test that proves the append
# shape itself is caught, now that the check is fixed.
# =============================================================================================

class TestVerifyShAppendTamperEvadesSubstringCheck(unittest.TestCase):

    def test_an_append_style_edit_that_keeps_the_original_line_as_a_substring_still_fails_L2(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = make_handoff_repo(tmp)
            run_trim(p, "--file", "HANDOFFS.md", "--cut", "2", "--write", "--today", "2026-02-01")
            live = p / "HANDOFFS.md"
            text = live.read_text(encoding="utf-8")
            before = text
            text = text.replace("# Handoff Receipts", "# Handoff Receipts EDITED", 1)
            self.assertNotEqual(text, before, "control: the tamper must actually change the file")
            self.assertIn("# Handoff Receipts", text,
                         "control: the tamper must be an APPEND -- the original line's text must "
                         "survive as a literal substring of the new line. That is the exact shape "
                         "BL-28 names; a full replacement (the sibling test above) is a different "
                         "shape and does not exercise this defect.")
            live.write_text(text, encoding="utf-8")
            shard = sorted((p / "docs" / "archive").glob("HANDOFFS-through-*.md"))[0]
            v = sh(p, "bash", str(shard) + ".verify.sh")
            self.assertIn("FAIL:", v.stdout, v.stdout)
            self.assertIn("L2 FRONT MATTER", v.stdout, v.stdout)
            self.assertNotEqual(v.returncode, 0)

    def test_the_regenerated_field_carve_out_still_works_after_the_fix(self):
        """NARROWED control — the exact-line-set fix must not turn field_reversible's own carve-out
        into a false FAIL. The regenerated-count line changes on every archive by construction and
        must still pass, exactly as `TestVerifyShHandoffFalsePositives` already proves for the
        pre-fix code; re-asserted here so a fix that over-corrects (e.g. by comparing raw line sets
        with no field_reversible exemption at all) is caught by this file too."""
        with tempfile.TemporaryDirectory() as tmp:
            p = make_handoff_repo(tmp)
            r = run_trim(p, "--file", "HANDOFFS.md", "--cut", "2", "--write", "--today", "2026-02-01")
            self.assertIn("[WROTE]", r.stdout, r.stdout)
            live = (p / "HANDOFFS.md").read_text(encoding="utf-8")
            self.assertIn("This file currently holds **2**", live,
                         "control: the regenerated field must actually have changed")
            shard = sorted((p / "docs" / "archive").glob("HANDOFFS-through-*.md"))[0]
            v = sh(p, "bash", str(shard) + ".verify.sh")
            self.assertIn("OK: L1, L2/front-matter, L3 hold", v.stdout, v.stdout)
            self.assertEqual(v.returncode, 0)


# =============================================================================================
# Issue #93, cause 2 -- the GENERATED .verify.sh's L2 "leaked" clause is a SUBSTRING test.
#
#     leaked = [ln for ln in bfront.splitlines()
#               if ln.strip() and len(ln.strip()) > 24 and (ln in sfront or ln in "".join(sr))]
#
# `ln in sfront` and `ln in "".join(sr)` are `str in str`: they ask whether the front-matter line
# occurs ANYWHERE in the shard's text, so an archived record that merely QUOTES a front-matter line
# mid-line (a receipt that cites `python3 methodology_trim.py --file HANDOFFS.md ...` in backticks)
# reads as that line having travelled into the shard. Nothing was lost; the proof goes red. Two of
# the ten false reds in the adopter issue #93 reports are this shape.
#
# A migration moves WHOLE lines, so whole-line membership is the right test for it. This class is
# the clause's first coverage -- before it, no test in this file named `leaked` at all. The fix is
# a PATCH (1.5.1): a correctness fix to what the tool writes, no new finding code, no new exit
# status -- the class of 1.1.2 and 1.1.3.
#
# THE CONTROLS ARE AS LOAD-BEARING AS THE FIX. Every one is built INSIDE the trim commit: the proof
# reads the shard as the commit that trimmed into it wrote it (one of the commits that ADDED the
# shard, `TRIM_ADDS`), so a tamper committed afterwards is invisible to it by design and a control
# built that way passes for the wrong reason: it can never fail.
# =============================================================================================

# > 24 characters, the length filter's threshold, so the clause is live for it.
LEAK_FM_LINE = "Newest on top; prepend-only. Archive when above N receipts."


class TestVerifyShLeakedTestsWholeLines(unittest.TestCase):

    def _trim_with_front_matter_line(self, tmp, quote=None, record_line=None, shard_front_line=None):
        """HANDOFFS.md whose front matter carries LEAK_FM_LINE; trim at --cut 2 and commit.

        `quote`            -- text spliced into an ARCHIVED record's commentary (S5 is archived at --cut 2).
        `record_line`      -- a line added as its OWN line in that record, so it is a whole record line.
        `shard_front_line` -- a line added to the shard's own front matter, inside the trim commit:
                              LEAK_FM_LINE whole is the defect the clause exists to catch.
        Returns (repo, shard). The proof is run by the caller."""
        p = make_handoff_repo(tmp)
        hf = p / "HANDOFFS.md"
        t = hf.read_text(encoding="utf-8")
        t = t.replace("This file currently holds **0**.\n",
                      "This file currently holds **0**.\n\n" + LEAK_FM_LINE + "\n", 1)
        self.assertIn(LEAK_FM_LINE + "\n", t, "control: the front matter must carry the line")
        if quote is not None:
            before = t
            t = t.replace("commentary about session 5.", "commentary about session 5, see " + quote, 1)
            self.assertNotEqual(t, before, "control: the quote must land in the record")
        if record_line is not None:
            before = t
            t = t.replace("commentary about session 5.", "commentary about session 5.\n" + record_line, 1)
            self.assertNotEqual(t, before, "control: the line must land in the record")
        hf.write_text(t, encoding="utf-8")
        sh(p, "git", "commit", "-qa", "--amend", "-m", "seed")
        r = run_trim(p, "--file", "HANDOFFS.md", "--cut", "2", "--write", "--today", "2026-02-01")
        self.assertIn("[WROTE]", r.stdout, r.stdout)
        shard = sorted((p / "docs" / "archive").glob("HANDOFFS-through-*.md"))[0]
        if shard_front_line is not None:
            st = shard.read_text(encoding="utf-8")
            first, rest = st.split("\n", 1)
            shard.write_text(first + "\n\n" + shard_front_line + "\n" + rest, encoding="utf-8")
        sh(p, "git", "add", "-A")
        sh(p, "git", "commit", "-qm", "trim")
        return p, shard

    def _proof(self, p, shard):
        return sh(p, "bash", str(shard) + ".verify.sh")

    def test_an_archived_record_quoting_a_front_matter_line_mid_line_is_not_a_leak(self):
        """The false red itself. The archived record contains the front-matter line, in backticks,
        inside a longer line -- as the substring but never as a line of its own. Nothing moved."""
        with tempfile.TemporaryDirectory() as tmp:
            p, shard = self._trim_with_front_matter_line(tmp, quote="`%s` in the front matter." % LEAK_FM_LINE)
            st = shard.read_text(encoding="utf-8")
            self.assertIn(LEAK_FM_LINE, st, "control: the archived record must contain the line's text")
            self.assertNotIn(LEAK_FM_LINE, st.splitlines(),
                             "control: ...but never as a whole line, which is what 'leaked' means")
            v = self._proof(p, shard)
            self.assertNotIn("L2 FRONT MATTER leaked", v.stdout, v.stdout)
            self.assertIn("OK: L1, L2/front-matter, L3 hold", v.stdout, v.stdout)
            self.assertEqual(v.returncode, 0, v.stdout)

    def test_a_front_matter_line_copied_whole_into_the_shards_front_matter_still_fails_L2(self):
        """NARROWED control -- the fix must not become 'never report a leak'. A whole front-matter
        line landing in the shard's own front matter is the defect the clause exists for."""
        with tempfile.TemporaryDirectory() as tmp:
            p, shard = self._trim_with_front_matter_line(tmp, shard_front_line=LEAK_FM_LINE)
            self.assertIn(LEAK_FM_LINE, shard.read_text(encoding="utf-8").splitlines(),
                          "control: the shard's own front matter must hold the whole line")
            v = self._proof(p, shard)
            self.assertIn("FAIL:", v.stdout, v.stdout)
            self.assertIn("L2 FRONT MATTER leaked 1 line(s)", v.stdout, v.stdout)
            self.assertNotEqual(v.returncode, 0)

    def test_a_front_matter_line_that_is_a_whole_line_of_an_archived_record_still_fails_L2(self):
        """NARROWED control -- the record half of the clause. Dropping `ln in <record lines>` while
        keeping the shard-front-matter half would pass the two tests above; this is the one that
        notices. It pins what the fix KEEPS: a record that repeats a front-matter line WHOLE still
        reads as a leak, a stated over-report narrower than the substring test it replaces."""
        with tempfile.TemporaryDirectory() as tmp:
            p, shard = self._trim_with_front_matter_line(tmp, record_line=LEAK_FM_LINE)
            self.assertIn(LEAK_FM_LINE, shard.read_text(encoding="utf-8").splitlines(),
                          "control: the archived record must hold the line as a line of its own")
            v = self._proof(p, shard)
            self.assertIn("FAIL:", v.stdout, v.stdout)
            self.assertIn("L2 FRONT MATTER leaked 1 line(s)", v.stdout, v.stdout)
            self.assertNotEqual(v.returncode, 0)

    def test_a_front_matter_line_quoted_mid_line_in_the_shards_own_front_matter_is_not_a_leak(self):
        """NARROWED control for the OTHER half of the clause: the shard's front matter is also tested
        by whole line. Making only the record half whole-line, and leaving `ln in sfront` a substring
        test, passes every test above; this is the one that notices."""
        with tempfile.TemporaryDirectory() as tmp:
            quoted = "see `%s` in the live file" % LEAK_FM_LINE
            p, shard = self._trim_with_front_matter_line(tmp, shard_front_line=quoted)
            st = shard.read_text(encoding="utf-8")
            self.assertIn(quoted, st.splitlines(), "control: the shard's front matter must hold the quote")
            self.assertNotIn(LEAK_FM_LINE, st.splitlines(),
                             "control: ...but never the line as a whole line")
            v = self._proof(p, shard)
            self.assertNotIn("L2 FRONT MATTER leaked", v.stdout, v.stdout)
            self.assertIn("OK: L1, L2/front-matter, L3 hold", v.stdout, v.stdout)
            self.assertEqual(v.returncode, 0, v.stdout)

    def test_a_short_front_matter_line_repeated_whole_in_a_record_is_not_a_leak(self):
        """NARROWED control for the length filter: the fix keeps `> 24`. `# Handoff Receipts` is 18
        characters, a front-matter line that any record can repeat without it meaning anything."""
        short = "# Handoff Receipts"
        self.assertLessEqual(len(short), 24, "control: the line must sit under the filter")
        with tempfile.TemporaryDirectory() as tmp:
            p, shard = self._trim_with_front_matter_line(tmp, record_line=short)
            self.assertIn(short, shard.read_text(encoding="utf-8").splitlines(),
                          "control: the archived record must hold the short line whole")
            v = self._proof(p, shard)
            self.assertNotIn("L2 FRONT MATTER leaked", v.stdout, v.stdout)
            self.assertIn("OK: L1, L2/front-matter, L3 hold", v.stdout, v.stdout)
            self.assertEqual(v.returncode, 0, v.stdout)


# =============================================================================================
# Issue #93, cause 1 -- a commit that FINALIZES a session's pending claim stub and trims in the
# same breath. Phase 1B commits record 0 of HANDOFFS.md as `status: pending`; Phase 3D overwrites
# it to `status: complete`; if the trim lands in that finalize's commit the proof reads record 0 as
# EDITED (its pre-trim bytes are the stub, which exist nowhere afterwards) and ends red, 8 times in
# the adopter issue #93 reports, with nothing lost.
#
# BL-27 refused to excuse a bundled frontier edit ("a real loss can have this exact shape"), and
# this keeps that: the verdict stays a FAIL. What changes is that the proof can now tell
# the stub shape from the loss shape, because the discriminator is not a guess -- the pre-trim
# record 0 matches the ledger's own declared stub marker (`LedgerSpec.stub_marker`, carried in the
# proof as `STUB_PATTERN`), the record that replaced it no longer does, nothing else is absent,
# the others are in order, and L2 holds. Then it is LABELLED, with its own exit status (4), in
# place of the generic L1/L3 pair. Anything short of all of that stays exactly as it was: exit 1.
#
# THE CONTROLS ARE AS LOAD-BEARING AS THE LABEL. A marker that was too loose would stamp a real
# edit "stub", so every near-miss below must stay exit 1 with no label -- a complete record 0
# edited, a stub that is still a stub, a stub finalized beside another record's edit, a stub
# finalized beside a front-matter edit, and a ledger that declares no marker at all. Every
# tamper is made BEFORE the one commit: the proof reads the trim commit's own
# contents.
# =============================================================================================

class TestVerifyShNamesAStubFinalize(unittest.TestCase):

    def _stub_repo(self, tmp):
        """make_handoff_repo with record 0 (S0, the frontier) committed as `status: pending`."""
        p = make_handoff_repo(tmp)
        hf = p / "HANDOFFS.md"
        t = hf.read_text(encoding="utf-8")
        t2, n = re.subn(r"(session: S0\ndate: [^\n]+\n)status: complete\n",
                        r"\1status: pending\n", t, count=1)
        self.assertEqual(n, 1, "control: record 0 must be seeded as a pending stub")
        hf.write_text(t2, encoding="utf-8")
        sh(p, "git", "commit", "-qa", "--amend", "-m", "seed")
        return p

    def _trim(self, p):
        r = run_trim(p, "--file", "HANDOFFS.md", "--cut", "2", "--write", "--today", "2026-02-01")
        self.assertIn("[WROTE]", r.stdout, r.stdout)
        return sorted((p / "docs" / "archive").glob("HANDOFFS-through-*.md"))[0]

    def _edit_live(self, p, old, new, why):
        live = p / "HANDOFFS.md"
        t = live.read_text(encoding="utf-8")
        t2 = t.replace(old, new, 1)
        self.assertNotEqual(t2, t, "control: %s" % why)
        live.write_text(t2, encoding="utf-8")

    def _commit(self, p, msg="trim + edit, bundled"):
        sh(p, "git", "add", "-A")
        sh(p, "git", "commit", "-qm", msg)

    def _proof(self, p, shard):
        return sh(p, "bash", str(shard) + ".verify.sh")

    def _stub_size(self, p):
        before = sh(p, "git", "show", "HEAD^:HANDOFFS.md").stdout
        z = mod.classify_zones(before, mod.LEDGERS["HANDOFFS.md"], mod.Result(Path("HANDOFFS.md")))
        return len(z.records()[0].encode("utf-8"))

    def test_a_pending_stub_finalized_in_the_trim_commit_is_labelled_and_exits_4(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = self._stub_repo(tmp)
            shard = self._trim(p)
            self._edit_live(p, "status: pending\n", "status: complete\n",
                            "record 0 must be finalized in the live ledger")
            self._commit(p, "trim + stub finalize, bundled")
            v = self._proof(p, shard)
            self.assertEqual(v.returncode, 4, v.stdout)
            self.assertIn("FAIL:", v.stdout, "labelled, but still a FAIL: " + v.stdout)
            self.assertIn("was a pending stub (%d B)" % self._stub_size(p), v.stdout, v.stdout)
            self.assertIn("was finalized in the trim commit", v.stdout, v.stdout)
            self.assertIn("the other 5 record(s) are byte-identical", v.stdout, v.stdout)
            self.assertNotIn("L1 records-zone concatenation is not byte-identical", v.stdout,
                             "the label REPLACES the generic L1/L3 pair, it does not sit beside it")
            self.assertNotIn("MISSING from live+shard", v.stdout, v.stdout)
            self.assertNotIn("OK:", v.stdout, "a labelled stub finalize must never read as a pass")
            self.assertIn("NOTE: exit 4, not 1:", v.stdout, "the label explains its own exit status")
            self.assertIn(TIMING_RULE, v.stdout, "...and states the timing rule")

    def test_a_stub_that_is_still_pending_after_the_trim_is_not_called_finalized(self):
        """NARROWED control. The label says FINALIZED, so it must not stamp a stub that was merely
        edited while pending: the replacing record still matches the marker."""
        with tempfile.TemporaryDirectory() as tmp:
            p = self._stub_repo(tmp)
            shard = self._trim(p)
            self._edit_live(p, "status: pending\nactive_task: x\n",
                            "status: pending\nactive_task: x (still claiming)\n",
                            "record 0 must change while staying pending")
            self._commit(p)
            v = self._proof(p, shard)
            self.assertEqual(v.returncode, 1, v.stdout)
            self.assertNotIn("pending stub", v.stdout, v.stdout)
            self.assertIn("NOTE:", v.stdout, "the generic frontier note still applies: " + v.stdout)

    def test_a_complete_record_0_edited_in_the_trim_commit_still_exits_1_with_no_stub_label(self):
        """NARROWED control -- the real-loss shape BL-27 protected: record 0 was a COMPLETE
        receipt before the trim and differs after it. Exit 1, the BL-27 note, never relabelled."""
        with tempfile.TemporaryDirectory() as tmp:
            p = make_handoff_repo(tmp)
            shard = self._trim(p)
            self._edit_live(p, "status: complete\nactive_task: x",
                            "status: complete\nactive_task: x (finalized)",
                            "record 0 must change")
            self._commit(p)
            v = self._proof(p, shard)
            self.assertEqual(v.returncode, 1, v.stdout)
            self.assertNotIn("pending stub", v.stdout, v.stdout)
            self.assertIn("NOTE:", v.stdout, v.stdout)
            self.assertIn("BL-27", v.stdout, v.stdout)

    def test_a_stub_finalize_beside_an_edit_to_another_record_is_not_labelled(self):
        """NARROWED control -- 'the other N records are byte-identical' must be TRUE for the label
        to print. A real loss riding in the same commit as a stub finalize keeps exit 1."""
        with tempfile.TemporaryDirectory() as tmp:
            p = self._stub_repo(tmp)
            shard = self._trim(p)
            self._edit_live(p, "status: pending\n", "status: complete\n",
                            "record 0 must be finalized")
            self._edit_live(p, "session: S1\n", "session: S1-TAMPERED\n",
                            "record 1 must be edited too")
            self._commit(p)
            v = self._proof(p, shard)
            self.assertEqual(v.returncode, 1, v.stdout)
            self.assertNotIn("pending stub", v.stdout, v.stdout)
            self.assertIn("L3 2 record(s) present before the trim are MISSING", v.stdout, v.stdout)

    def test_a_stub_finalize_beside_a_reorder_of_other_records_is_not_labelled(self):
        """NARROWED control for the ORDER half of 'the other records are byte-identical'. Once the
        stub is the only absent record, the others are equal as a SET by construction; a reorder is
        the one way they can still differ, and the label must not cover it."""
        with tempfile.TemporaryDirectory() as tmp:
            p = self._stub_repo(tmp)
            shard = self._trim(p)
            self._edit_live(p, "status: pending\n", "status: complete\n",
                            "record 0 must be finalized")
            marker = "```handoff\n"
            parts = shard.read_text(encoding="utf-8").split(marker)
            self.assertGreaterEqual(len(parts), 4, "control: the shard must hold at least 3 records")
            parts[1], parts[2] = parts[2], parts[1]
            shard.write_text(marker.join(parts), encoding="utf-8")
            self._commit(p)
            v = self._proof(p, shard)
            self.assertEqual(v.returncode, 1, v.stdout)
            self.assertNotIn("pending stub", v.stdout, v.stdout)
            self.assertIn("FAIL:", v.stdout, v.stdout)

    def test_a_stub_finalize_beside_a_front_matter_edit_is_not_labelled(self):
        """NARROWED control -- the label also needs L2 to hold. A front-matter line lost in the
        same commit is a failure the label must not hide."""
        with tempfile.TemporaryDirectory() as tmp:
            p = self._stub_repo(tmp)
            shard = self._trim(p)
            self._edit_live(p, "status: pending\n", "status: complete\n",
                            "record 0 must be finalized")
            self._edit_live(p, "# Handoff Receipts", "# TAMPERED", "a front-matter line must be replaced")
            self._commit(p)
            v = self._proof(p, shard)
            self.assertEqual(v.returncode, 1, v.stdout)
            self.assertIn("L2 FRONT MATTER", v.stdout, v.stdout)
            self.assertNotIn("pending stub", v.stdout, v.stdout)

    def test_the_proofs_grammar_carries_the_ledgers_stub_pattern(self):
        """The marker must travel IN the proof (a frozen script cannot consult a ledger table), on
        the same footing as REGEN_PATTERNS: HANDOFFS.md declares one, CHANGELOG.md declares none."""
        def pattern_of(proof_text):
            m = re.search(r"^STUB_PATTERN = (.*)$", proof_text, re.M)
            self.assertIsNotNone(m, "the proof must carry a STUB_PATTERN line")
            return ast.literal_eval(m.group(1))

        with tempfile.TemporaryDirectory() as tmp:
            p = self._stub_repo(tmp)
            shard = self._trim(p)
            pat = pattern_of((shard.parent / (shard.name + ".verify.sh")).read_text(encoding="utf-8"))
            def receipt(line):                      # the marker is scoped to the receipt's own fence
                return "```handoff\nsession: S1\n%s\ny: z\n```\n" % line
            self.assertTrue(re.search(pat, receipt("status: pending"), re.M),
                            "the HANDOFFS marker must match a pending line")
            self.assertFalse(re.search(pat, receipt("status: complete"), re.M),
                             "...and must not match a complete one")
            self.assertFalse(re.search(pat, receipt("next_steps: grep `status: pending` here"), re.M),
                             "...nor a line that merely quotes the marker")
            self.assertFalse(re.search(pat, receipt("next_steps: the stub reads status: pending"), re.M),
                             "...nor one that ENDS with it, so the marker is anchored at the line's start")
            self.assertFalse(re.search(pat, "x\nstatus: pending\ny\n", re.M),
                             "...nor a bare line outside any receipt fence (TestTheHandoffsStubMarkerIsScopedToItsFence)")
        with tempfile.TemporaryDirectory() as tmp:
            p = make_repo(tmp)
            r = run_trim(p, "--file", "CHANGELOG.md", "--write", "--today", "2026-02-01")
            self.assertIn("[WROTE]", r.stdout, r.stdout)
            shard = sorted((p / "docs" / "archive").glob("CHANGELOG-through-*.md"))[0]
            self.assertEqual(
                pattern_of((shard.parent / (shard.name + ".verify.sh")).read_text(encoding="utf-8")), "",
                "CHANGELOG.md declares no stub marker: its committed entries are never edited in place "
                "(FRAMEWORK_APPARATUS.md, The Action Ledger, Lifecycle), so a claim entry that still "
                "reads (in progress) is a FINAL record, not a stub awaiting its finalize")
        self.assertIsNone(mod.LEDGERS["CHANGELOG.md"].stub_marker)
        self.assertIsNotNone(mod.LEDGERS["HANDOFFS.md"].stub_marker)

    def test_a_ledger_that_declares_no_stub_marker_labels_nothing_and_says_so(self):
        """NARROWED control. CHANGELOG.md's record 0 is seeded as a claim-shaped `(in progress)`
        entry and its body is edited in the trim commit: with no marker declared the proof cannot
        tell this from any other frontier edit, stays exit 1, and its note SAYS that."""
        with tempfile.TemporaryDirectory() as tmp:
            p = make_repo(tmp)
            cl = p / "CHANGELOG.md"
            t = cl.read_text(encoding="utf-8")
            t2 = t.replace("[ad hoc] entry 0\n", "[ad hoc] entry 0 claim (in progress)\n", 1)
            self.assertNotEqual(t2, t, "control: record 0 must be seeded claim-shaped")
            cl.write_text(t2, encoding="utf-8")
            sh(p, "git", "commit", "-qa", "--amend", "-m", "seed")
            r = run_trim(p, "--file", "CHANGELOG.md", "--write", "--today", "2026-02-01")
            self.assertIn("[WROTE]", r.stdout, r.stdout)
            shard = sorted((p / "docs" / "archive").glob("CHANGELOG-through-*.md"))[0]
            live = cl.read_text(encoding="utf-8")
            live2 = live.replace("see [the runner](SESSION_RUNNER.md)",
                                 "TAMPERED see [the runner](SESSION_RUNNER.md)", 1)
            self.assertNotEqual(live2, live, "control: record 0's body must change")
            cl.write_text(live2, encoding="utf-8")
            self._commit(p)
            v = self._proof(p, shard)
            self.assertEqual(v.returncode, 1, v.stdout)
            self.assertNotIn("pending stub", v.stdout, v.stdout)
            self.assertIn("NOTE:", v.stdout, v.stdout)
            self.assertIn("declares no stub marker", v.stdout, v.stdout)


# =============================================================================================
# Issue #93, cause 1, the PREVENT half -- a write-time guard. The proof can only NAME a stub
# finalize after the fact; the writer can see the bad state coming. Two orders reach it:
#
#   A. the claim is committed and record 0 is still `status: pending` when the trimmer runs
#      (the session then finalizes it and commits both): FRONTIER_PENDING_STUB.
#   B. the session finalized record 0 FIRST, uncommitted, then ran the trimmer: record 0 is
#      complete at write time, but HEAD's record 0 was a stub and the working tree no longer
#      holds it: FRONTIER_FINALIZE_UNCOMMITTED.
#
# Both are ADVISORY (exit 0, the write proceeds): the tool names the consequence and the two ways
# out, and refuses nothing, because a trim that bundles a finalize is lossless and is still the
# operator's call. The guard keys on the ledger's declared stub_marker, so a ledger that declares
# none is silent. It is silent on a clean tree, on a stub that is not the frontier, and on a
# dirty ledger whose HEAD record 0 was never a stub (that edit is the proof's real-loss shape,
# not this guard's).
# =============================================================================================

TIMING_RULE = "a commit of its own, never in the same commit that edits record 0"


class TestWriteTimeGuardForAStubFinalize(unittest.TestCase):

    def _repo(self, tmp, pending=(0,)):
        """make_handoff_repo with the named records committed as `status: pending`."""
        p = make_handoff_repo(tmp)
        hf = p / "HANDOFFS.md"
        t = hf.read_text(encoding="utf-8")
        for i in pending:
            t, n = re.subn(r"(session: S%d\ndate: [^\n]+\n)status: complete\n" % i,
                           r"\1status: pending\n", t, count=1)
            self.assertEqual(n, 1, "control: S%d must be seeded pending" % i)
        hf.write_text(t, encoding="utf-8")
        sh(p, "git", "commit", "-qa", "--amend", "-m", "seed")
        return p

    def _codes(self, p, **kw):
        return ev(p, "HANDOFFS.md", cut="2", **kw)

    def _touch_ledger(self, p):
        """A commit that touches HANDOFFS.md must also record itself in CHANGELOG.md, or the trimmer's
        own P1 check refuses to run (the undocumented set is non-empty) and the guard is never reached."""
        cl = p / "CHANGELOG.md"
        t = cl.read_text(encoding="utf-8")
        at = t.index("### ")
        cl.write_text(t[:at] + "### 2026-01-31 · [ad hoc] a documented commit\n\nbody\n\n" + t[at:],
                      encoding="utf-8")

    def test_a_pending_stub_at_record_0_fires_the_guard_and_names_the_one_rule(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = self._repo(tmp)
            r = run_trim(p, "--file", "HANDOFFS.md", "--cut", "2", "--today", "2026-02-01")
            self.assertIn("[FRONTIER_PENDING_STUB]", r.stdout, r.stdout)
            self.assertIn("[DRY_RUN]", r.stdout, "the guard is advisory: the dry run still completes")
            self.assertEqual(r.returncode, 0, "advisory, so exit 0: " + r.stdout)
            self.assertIn(TIMING_RULE, " ".join(r.stdout.split()), "the message names the rule")
            self.assertEqual(sh(p, "git", "status", "--porcelain").stdout.strip(), "",
                             "a dry run writes nothing")

    def test_the_guard_does_not_refuse_the_write(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = self._repo(tmp)
            r = run_trim(p, "--file", "HANDOFFS.md", "--cut", "2", "--write", "--today", "2026-02-01")
            self.assertIn("[FRONTIER_PENDING_STUB]", r.stdout, r.stdout)
            self.assertIn("[WROTE]", r.stdout, "advisory, never a refusal: " + r.stdout)
            self.assertEqual(r.returncode, 0, r.stdout)

    def test_a_stub_finalized_in_the_tree_but_not_committed_fires_the_other_order(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = self._repo(tmp)
            hf = p / "HANDOFFS.md"
            t = hf.read_text(encoding="utf-8")
            t2 = t.replace("status: pending\n", "status: complete\n", 1)
            self.assertNotEqual(t2, t, "control: record 0 must be finalized in the working tree")
            hf.write_text(t2, encoding="utf-8")
            self.assertEqual(sh(p, "git", "status", "--porcelain", "HANDOFFS.md").stdout.split()[0], "M",
                             "control: the finalize is uncommitted")
            r = self._codes(p)
            self.assertIn("FRONTIER_FINALIZE_UNCOMMITTED", r.codes, r.codes)
            self.assertNotIn("FRONTIER_PENDING_STUB", r.codes,
                             "record 0 is complete at write time, so order A does not apply")
            self.assertEqual(r.exit, 0, "advisory")
            msg = next(f.message for f in r.findings if f.code == "FRONTIER_FINALIZE_UNCOMMITTED")
            self.assertIn("commit the finalize first", msg, "the way out")
            self.assertIn(TIMING_RULE, " ".join(msg.split()))

    def test_the_advised_order_gives_a_passing_proof(self):
        """The message's way out must WORK: finalize and commit, then trim in its own commit."""
        with tempfile.TemporaryDirectory() as tmp:
            p = self._repo(tmp)
            hf = p / "HANDOFFS.md"
            hf.write_text(hf.read_text(encoding="utf-8").replace("status: pending\n", "status: complete\n", 1),
                          encoding="utf-8")
            self._touch_ledger(p)
            sh(p, "git", "commit", "-qam", "finalize record 0")
            r = ev(p, "HANDOFFS.md", cut="2", write=True)
            self.assertNotIn("FRONTIER_PENDING_STUB", r.codes, r.codes)
            self.assertNotIn("FRONTIER_FINALIZE_UNCOMMITTED", r.codes, r.codes)
            self.assertIn("WROTE", r.codes, r.codes)
            sh(p, "git", "add", "-A")
            sh(p, "git", "commit", "-qm", "trim")
            shard = sorted((p / "docs" / "archive").glob("HANDOFFS-through-*.md"))[0]
            v = sh(p, "bash", str(shard) + ".verify.sh")
            self.assertEqual(v.returncode, 0, v.stdout)
            self.assertIn("OK: L1, L2/front-matter, L3 hold", v.stdout, v.stdout)

    def test_a_clean_ledger_with_a_complete_record_0_is_silent(self):
        with tempfile.TemporaryDirectory() as tmp:
            r = ev(make_handoff_repo(tmp), "HANDOFFS.md", cut="2")
            self.assertNotIn("FRONTIER_PENDING_STUB", r.codes, r.codes)
            self.assertNotIn("FRONTIER_FINALIZE_UNCOMMITTED", r.codes, r.codes)

    def test_a_stub_that_is_not_the_frontier_is_silent(self):
        """A pending record BELOW record 0 is not what a trim commit would finalize."""
        with tempfile.TemporaryDirectory() as tmp:
            r = self._codes(self._repo(tmp, pending=(1,)))
            self.assertNotIn("FRONTIER_PENDING_STUB", r.codes, r.codes)
            self.assertNotIn("FRONTIER_FINALIZE_UNCOMMITTED", r.codes, r.codes)

    def test_an_edit_to_a_record_that_was_never_a_stub_is_not_this_guards_business(self):
        """A COMPLETE record 0 edited in the tree is the real-loss shape; the proof handles it and
        the guard, which is about stubs, stays out."""
        with tempfile.TemporaryDirectory() as tmp:
            p = make_handoff_repo(tmp)
            hf = p / "HANDOFFS.md"
            t = hf.read_text(encoding="utf-8")
            t2 = t.replace("active_task: x", "active_task: x (edited)", 1)
            self.assertNotEqual(t2, t, "control: record 0 must change")
            hf.write_text(t2, encoding="utf-8")
            r = ev(p, "HANDOFFS.md", cut="2")
            self.assertNotIn("FRONTIER_PENDING_STUB", r.codes, r.codes)
            self.assertNotIn("FRONTIER_FINALIZE_UNCOMMITTED", r.codes, r.codes)

    def test_a_record_prepended_above_a_committed_stub_does_not_fire_the_other_order(self):
        """NARROWED control for order B. HEAD's stub is still in the ledger, one position down, so
        nothing finalized it: the guard asks whether HEAD's stub is ABSENT, not whether record 0
        moved."""
        with tempfile.TemporaryDirectory() as tmp:
            p = self._repo(tmp)
            hf = p / "HANDOFFS.md"
            t = hf.read_text(encoding="utf-8")
            at = t.index("```handoff\n")
            new = "```handoff\nsession: S99\ndate: 2026-02-02\nstatus: complete\nactive_task: y\n```\n\n---\n\n"
            hf.write_text(t[:at] + new + t[at:], encoding="utf-8")
            r = ev(p, "HANDOFFS.md", cut="2")
            self.assertNotIn("FRONTIER_PENDING_STUB", r.codes, "the new record 0 is complete: " + str(r.codes))
            self.assertNotIn("FRONTIER_FINALIZE_UNCOMMITTED", r.codes, r.codes)

    def test_a_checkout_that_converts_line_endings_is_not_read_as_a_finalize(self):
        """NARROWED control for the CRLF fold. HEAD's stub is still in the ledger below a new record,
        but the working copy was checked out with CRLF endings, so its text differs byte for byte.
        Line-ending conversion is not an edit, and reading it as one would cry wolf on Windows."""
        with tempfile.TemporaryDirectory() as tmp:
            p = self._repo(tmp)
            hf = p / "HANDOFFS.md"
            t = hf.read_text(encoding="utf-8")
            at = t.index("```handoff\n")
            new = "```handoff\nsession: S99\ndate: 2026-02-02\nstatus: complete\nactive_task: y\n```\n\n---\n\n"
            t = t[:at] + new + t[at:]
            hf.write_bytes(t.replace("\n", "\r\n").encode("utf-8"))
            self.assertIn(b"\r\n", hf.read_bytes(), "control: the working copy must be CRLF")
            r = ev(p, "HANDOFFS.md", cut="2")
            self.assertIn("DRY_RUN", r.codes, "control: the guard's neighbours must still run: " + str(r.codes))
            self.assertNotIn("FRONTIER_FINALIZE_UNCOMMITTED", r.codes, r.codes)
            self.assertNotIn("FRONTIER_PENDING_STUB", r.codes, r.codes)

    def test_a_ledger_that_declares_no_stub_marker_is_silent(self):
        """CHANGELOG.md declares no marker: a claim entry reading (in progress) at record 0 is a FINAL
        record there, and warning about it on every trim would teach everyone to ignore the guard."""
        with tempfile.TemporaryDirectory() as tmp:
            p = make_repo(tmp)
            cl = p / "CHANGELOG.md"
            t = cl.read_text(encoding="utf-8")
            t2 = t.replace("[ad hoc] entry 0\n", "[ad hoc] entry 0 claim (in progress)\n", 1)
            self.assertNotEqual(t2, t, "control: record 0 must be claim-shaped")
            cl.write_text(t2, encoding="utf-8")
            sh(p, "git", "commit", "-qa", "--amend", "-m", "seed")
            r = ev(p, "CHANGELOG.md", cut="2")
            self.assertNotIn("FRONTIER_PENDING_STUB", r.codes, r.codes)
            self.assertNotIn("FRONTIER_FINALIZE_UNCOMMITTED", r.codes, r.codes)
            self.assertEqual(r.exit, 0)

    def _untrack_receipts(self, p):
        sh(p, "git", "rm", "-q", "--cached", "HANDOFFS.md")
        self._touch_ledger(p)
        sh(p, "git", "commit", "-qam", "untrack the receipt ledger")
        self.assertNotEqual(sh(p, "git", "show", "HEAD:HANDOFFS.md").returncode, 0,
                            "control: HEAD must hold no HANDOFFS.md")
        self.assertTrue((p / "HANDOFFS.md").is_file(), "control: the working file must remain")

    def test_an_untracked_ledger_still_fires_order_A(self):
        """No HEAD version of the ledger: order B cannot be judged, but order A needs only the working
        file and still fires."""
        with tempfile.TemporaryDirectory() as tmp:
            p = self._repo(tmp)
            self._untrack_receipts(p)
            self.assertIn("FRONTIER_PENDING_STUB", self._codes(p).codes)

    def test_an_untracked_ledger_with_a_complete_record_0_skips_order_B_without_crashing(self):
        """NARROWED control for the missing-HEAD branch. With a COMPLETE record 0 order A does not
        fire, so this is the only test that reaches the `git show HEAD:` lookup and sees it fail."""
        with tempfile.TemporaryDirectory() as tmp:
            p = self._repo(tmp, pending=())
            self._untrack_receipts(p)
            r = self._codes(p)
            self.assertIn("DRY_RUN", r.codes, "control: the run must complete: " + str(r.codes))
            self.assertNotIn("FRONTIER_PENDING_STUB", r.codes, r.codes)
            self.assertNotIn("FRONTIER_FINALIZE_UNCOMMITTED", r.codes, r.codes)


# =============================================================================================
# Issue #93, the third layer -- SAY THE SAME THING EVERYWHERE. The rule that makes a trim lossless-
# and-green is a timing one (give the trim a commit of its own, never in the same commit that edits
# record 0 -- the finalize that replaces a pending stub). It lived only in the repo's habits
# while the proof's own note told the reader that bundling was "this repository's own established
# practice": a file's instructions and its verifier disagreeing, where only the verifier is
# mechanical. These tests pin the same words in every place a reader meets the rule -- the writer's
# two warnings, the proof's two notes and the distributed prose -- and pin the retired claim gone.
# =============================================================================================

class TestTheTimingRuleIsStatedTheSameEverywhere(unittest.TestCase):

    def test_the_constant_the_writer_uses_carries_the_rule(self):
        self.assertIn(TIMING_RULE, mod.TRIM_TIMING_RULE)

    def test_the_front_matter_rule_is_the_same_rule_in_the_writer_and_the_prose(self):
        self.assertIn(FRONT_MATTER_RULE, mod.TRIM_FRONT_MATTER_RULE)
        prose = " ".join((REPO / "FRAMEWORK_APPARATUS.md").read_text(encoding="utf-8").split())
        self.assertIn("FRONTIER_FRONT_MATTER_UNCOMMITTED", prose,
                      "FRAMEWORK_APPARATUS.md must name the third warning beside the other two")
        self.assertIn("commit the front-matter edit first, then give the trim a commit of its own", prose)

    def test_the_distributed_prose_carries_the_rule(self):
        prose = " ".join((REPO / "FRAMEWORK_APPARATUS.md").read_text(encoding="utf-8").split())
        self.assertIn(TIMING_RULE, prose,
                      "FRAMEWORK_APPARATUS.md, The Action Ledger, must state the timing rule in the same words")
        self.assertIn("committed on its own while record 0 is a stub", prose,
                      "...and the prose must say what is fine, not only what is not")

    def test_the_proofs_generic_frontier_note_carries_the_rule_and_not_the_retired_claim(self):
        with tempfile.TemporaryDirectory() as tmp:
            helper = TestVerifyShNamesAStubFinalize()
            p = make_handoff_repo(tmp)
            shard = helper._trim(p)
            helper._edit_live(p, "status: complete\nactive_task: x",
                              "status: complete\nactive_task: x (finalized)", "record 0 must change")
            helper._commit(p)
            v = helper._proof(p, shard)
            self.assertEqual(v.returncode, 1, v.stdout)
            self.assertIn(TIMING_RULE, v.stdout, v.stdout)
            self.assertNotIn("established practice", v.stdout, v.stdout)
            self.assertNotIn("own practice bundles", v.stdout, v.stdout)

    def test_the_proofs_stub_note_carries_the_rule(self):
        with tempfile.TemporaryDirectory() as tmp:
            helper = TestVerifyShNamesAStubFinalize()
            p = helper._stub_repo(tmp)
            shard = helper._trim(p)
            helper._edit_live(p, "status: pending\n", "status: complete\n", "record 0 must be finalized")
            helper._commit(p)
            v = helper._proof(p, shard)
            self.assertEqual(v.returncode, 4, v.stdout)
            self.assertIn(TIMING_RULE, v.stdout, v.stdout)

    def test_the_template_no_longer_asserts_bundling_is_this_repositorys_practice(self):
        self.assertNotIn("established practice", mod.VERIFY_TEMPLATE)
        self.assertNotIn("own practice bundles", mod.VERIFY_TEMPLATE)


# =============================================================================================
# Issue #93, cause 3 -- `--reverify <shard>`. A proof is a FROZEN artifact, so a fix to the
# template (the whole-line `leaked` test, the stub label) never reaches a proof already written, and
# an adopter is left holding red proofs of lossless trims with no way to ask what today's template
# says. The flag takes the shard, lifts LIVE, SHARD and the record grammar out of its frozen
# `.verify.sh`, fills TODAY'S template with them, runs it, and prints the verdict under a banner
# that says exactly what it is. It writes nothing -- a test asserts the repository is byte-for-byte
# and mtime-for-mtime what it was -- and it leaves the frozen proof alone.
#
# TWO THINGS MAKE THE FLAG SAFE TO POINT AT A TREE YOU DO NOT TRUST, and both are tested by
# driving the attack, not by reading the guard: the lifted text is spliced into a shell assignment
# and into Python source that the generated proof then EXECUTES, so each lifted line must be in the
# exact form the template writes and anything else is refused by name. And the verdict is a claim
# about today's logic, NOT about the artifact that was shipped, so the banner says so.
# =============================================================================================

REVERIFY_REQUIRED_LINES = ("LIVE", "SHARD", "RECORD_KIND", "RECORD_START", "FENCE_INFO", "FOOTER_MODE")


class TestReverify(unittest.TestCase):

    def _trimmed(self, tmp):
        """make_handoff_repo, trimmed at --cut 2 and committed. Returns (repo, shard path relative
        to the repo root, as the proof names it)."""
        p = make_handoff_repo(tmp)
        r = run_trim(p, "--file", "HANDOFFS.md", "--cut", "2", "--write", "--today", "2026-02-01")
        self.assertIn("[WROTE]", r.stdout, r.stdout)
        sh(p, "git", "add", "-A")
        sh(p, "git", "commit", "-qm", "trim")
        shard = sorted((p / "docs" / "archive").glob("HANDOFFS-through-*.md"))[0]
        return p, shard.relative_to(p).as_posix()

    def _rv(self, p, shard, *extra):
        return run_trim(p, "--reverify", shard, *extra)

    def _snapshot(self, p):
        """Everything a read-only mode must leave alone: every file (size and mtime) and every
        directory outside .git, plus what git reports about the tree and its refs."""
        seen = {}
        for root, dirs, names in os.walk(str(p)):
            dirs[:] = [d for d in dirs if d != ".git"]
            for n in dirs:
                seen[os.path.relpath(os.path.join(root, n), str(p))] = "dir"
            for n in names:
                fp = os.path.join(root, n)
                st = os.stat(fp)
                seen[os.path.relpath(fp, str(p))] = (st.st_size, st.st_mtime_ns)
        return (seen,
                sh(p, "git", "status", "--porcelain", "--untracked-files=all").stdout,
                sh(p, "git", "rev-parse", "HEAD").stdout,
                sh(p, "git", "for-each-ref").stdout,
                sh(p, "git", "stash", "list").stdout)

    def _proof_path(self, p, shard):
        return p / (shard + ".verify.sh")

    def _rewrite_proof(self, p, shard, fn, why):
        path = self._proof_path(p, shard)
        t = path.read_text(encoding="utf-8")
        t2 = fn(t)
        self.assertNotEqual(t2, t, "control: %s" % why)
        path.write_text(t2, encoding="utf-8")
        return t

    @staticmethod
    def _drop_line(key):
        return lambda t: re.sub(r"^%s(?: = |=).*\n" % re.escape(key), "", t, count=1, flags=re.M)

    @staticmethod
    def _as_written_before_the_stub_label(t):
        """The proof as a 1.5.x trimmer wrote it: no STUB_PATTERN line, and no stub marker to act
        on. The label logic stays in the body but is disabled by STUB being None, so this frozen
        stand-in behaves as the older template did (generic note, exit 1)."""
        t2 = re.sub(r"# Issue #93: what a PENDING STUB.*?\nSTUB = re\.compile\(.*?\n",
                    "STUB = None\n", t, count=1, flags=re.S)
        return t2.replace("generated by methodology_trim.py v%s." % mod.TRIM_VERSION,
                          "generated by methodology_trim.py v1.5.0.")

    # --- the capability ---------------------------------------------------------------------

    def test_a_lossless_trims_proof_rederives_green_and_the_banner_says_what_it_is(self):
        with tempfile.TemporaryDirectory() as tmp:
            p, shard = self._trimmed(tmp)
            r = self._rv(p, shard)
            self.assertEqual(r.returncode, 0, r.stdout)
            self.assertIn("[REVERIFY_BANNER]", r.stdout)
            self.assertIn("re-derived by methodology_trim.py v%s" % mod.TRIM_VERSION, r.stdout)
            self.assertIn("written by v%s" % mod.TRIM_VERSION, r.stdout,
                          "the banner names the version that wrote the frozen proof")
            self.assertIn("NOT the artifact that was shipped", r.stdout)
            self.assertIn("Nothing was written", r.stdout)
            self.assertIn("[REVERIFY_VERDICT]", r.stdout)
            self.assertIn("OK: L1, L2/front-matter, L3 hold", r.stdout, r.stdout)

    def test_it_writes_nothing_on_a_green_a_red_and_a_refused_shard(self):
        with tempfile.TemporaryDirectory() as tmp:
            p, shard = self._trimmed(tmp)
            (p / "scratch.txt").write_text("untracked\n", encoding="utf-8")
            with open(str(p / "CHANGELOG.md"), "a", encoding="utf-8") as fh:
                fh.write("\nan uncommitted edit\n")
            before = self._snapshot(p)
            green = self._rv(p, shard)
            self.assertEqual(green.returncode, 0, green.stdout)
            self.assertEqual(self._snapshot(p), before, "a green re-derive must write nothing")
            self._proof_path(p, shard).rename(p / "moved.verify.sh")
            before = self._snapshot(p)
            refused = self._rv(p, shard)
            self.assertEqual(refused.returncode, 3, refused.stdout)
            self.assertIn("[REVERIFY_NO_PROOF]", refused.stdout)
            self.assertEqual(self._snapshot(p), before, "a refused re-derive must write nothing")
            (p / "moved.verify.sh").rename(self._proof_path(p, shard))
        with tempfile.TemporaryDirectory() as tmp:
            helper = TestVerifyShLeakedTestsWholeLines()
            p, shard_path = helper._trim_with_front_matter_line(tmp, record_line=LEAK_FM_LINE)
            shard = shard_path.relative_to(p).as_posix()
            before = self._snapshot(p)
            red = self._rv(p, shard)
            self.assertEqual(red.returncode, 1, "control: this fixture must re-derive RED\n" + red.stdout)
            self.assertIn("L2 FRONT MATTER leaked", red.stdout)
            self.assertEqual(self._snapshot(p), before, "a red re-derive must write nothing")

    def test_a_frozen_red_proof_is_rederived_green_and_the_frozen_proof_is_left_alone(self):
        """The headline. Cause 2's false red: an archived record QUOTES a front-matter line
        mid-line. The proof as 1.5.0 wrote it reads that as a leak; today's template does not."""
        with tempfile.TemporaryDirectory() as tmp:
            helper = TestVerifyShLeakedTestsWholeLines()
            p, shard_path = helper._trim_with_front_matter_line(
                tmp, quote="`%s` in the front matter." % LEAK_FM_LINE)
            shard = shard_path.relative_to(p).as_posix()
            old = ('leaked = [ln for ln in bfront.splitlines()\n'
                   '          if ln.strip() and len(ln.strip()) > 24 and (ln in sfront or ln in "".join(sr))]')
            new = ('sfront_lines = set(sfront.splitlines())\n'
                   'sr_lines = set("".join(sr).splitlines())\n'
                   'leaked = [ln for ln in bfront.splitlines()\n'
                   '          if ln.strip() and len(ln.strip()) > 24 and (ln in sfront_lines or ln in sr_lines)]')
            self.assertIn(new, self._proof_path(p, shard).read_text(encoding="utf-8"),
                          "control: the template under test must carry the whole-line clause")
            self._rewrite_proof(
                p, shard, lambda t: self._as_written_before_the_stub_label(t.replace(new, old, 1)),
                "the proof must be rewritten as 1.5.0 wrote it")
            sh(p, "git", "commit", "-qam", "the frozen proof, as 1.5.0 wrote it")
            frozen = sh(p, "bash", str(self._proof_path(p, shard)))
            self.assertEqual(frozen.returncode, 1, "control: the frozen proof is the false red\n" + frozen.stdout)
            self.assertIn("L2 FRONT MATTER leaked", frozen.stdout)
            proof_before = self._proof_path(p, shard).read_bytes()
            shard_before = (p / shard).read_bytes()
            r = self._rv(p, shard)
            self.assertEqual(r.returncode, 0, r.stdout)
            self.assertIn("OK: L1, L2/front-matter, L3 hold", r.stdout, r.stdout)
            self.assertNotIn("L2 FRONT MATTER leaked", r.stdout)
            self.assertIn("written by v1.5.0", r.stdout)
            self.assertEqual(self._proof_path(p, shard).read_bytes(), proof_before,
                             "the frozen proof is an artifact: re-deriving must not touch it")
            self.assertEqual((p / shard).read_bytes(), shard_before)

    def test_a_proof_older_than_the_stub_label_is_rederived_with_the_label_from_the_ledger_table(self):
        """A frozen proof carries no STUB_PATTERN (it predates 1.6.0), so a re-derive that read the
        marker only from the proof would label nothing. It comes from LEDGERS by the LIVE basename."""
        with tempfile.TemporaryDirectory() as tmp:
            helper = TestVerifyShNamesAStubFinalize()
            p = helper._stub_repo(tmp)
            shard_path = helper._trim(p)
            helper._edit_live(p, "status: pending\n", "status: complete\n",
                              "record 0 must be finalized in the live ledger")
            helper._commit(p, "trim + stub finalize, bundled")
            shard = shard_path.relative_to(p).as_posix()
            self._rewrite_proof(p, shard, self._as_written_before_the_stub_label,
                                "the proof must be rewritten as 1.5.x wrote it")
            self.assertNotIn("STUB_PATTERN", self._proof_path(p, shard).read_text(encoding="utf-8"),
                             "control: the frozen stand-in must carry no STUB_PATTERN line")
            frozen = sh(p, "bash", str(self._proof_path(p, shard)))
            self.assertEqual(frozen.returncode, 1, "control: the frozen proof cannot name it\n" + frozen.stdout)
            self.assertNotIn("pending stub", frozen.stdout)
            r = self._rv(p, shard)
            self.assertEqual(r.returncode, 4, r.stdout)
            self.assertIn("was a pending stub", r.stdout, r.stdout)
            self.assertIn("[REVERIFY_SUBSTITUTED]", r.stdout)
            self.assertIn("STUB_PATTERN", r.stdout)
            self.assertIn("HANDOFFS.md", r.stdout, "the substitution names the basename it was keyed by")
            self.assertIn("status: pending", self._stub_pattern_note(r),
                          "...and its own line shows the marker it supplied")

    def _stub_pattern_note(self, r):
        """The one [REVERIFY_SUBSTITUTED] line that names STUB_PATTERN (a finding prints on one line)."""
        lines = [ln for ln in r.stdout.splitlines()
                 if "[REVERIFY_SUBSTITUTED]" in ln and "STUB_PATTERN" in ln]
        self.assertEqual(len(lines), 1, r.stdout)
        return lines[0]

    def test_a_ledger_the_table_has_no_entry_for_is_said_to_have_no_entry(self):
        """The maintainer's follow-up on #94: for a shard of a file that is not in the ledger table
        at all (a project's own ledger), the substitution said 'the ledger table declares none for
        the live basename', which reads as 'the entry declares no marker'. It must say the table has
        no entry, and keep re-deriving with no stub marker."""
        with tempfile.TemporaryDirectory() as tmp:
            p, shard = self._trimmed(tmp)
            self._rewrite_proof(
                p, shard,
                lambda t: self._as_written_before_the_stub_label(t).replace(
                    "LIVE=HANDOFFS.md", "LIVE=LOCAL_LEDGER.md"),
                "the proof must name a live ledger the table lacks")
            note = self._stub_pattern_note(self._rv(p, shard))
            self.assertIn("has no entry for LOCAL_LEDGER.md", note)
            self.assertNotIn("declares", note, "the entry-less case must not claim an entry declares anything")
            self.assertIn("no stub finalize is recognised", note)

    def test_a_table_entry_that_declares_no_marker_is_said_to_declare_none(self):
        """The other case the old sentence covered: CHANGELOG.md IS in the table and declares no stub
        marker on purpose. That is what 'declares none' is true of, so it keeps the word."""
        with tempfile.TemporaryDirectory() as tmp:
            p = make_handoff_repo(tmp)
            r = run_trim(p, "--file", "CHANGELOG.md", "--cut", "2", "--write", "--today", "2026-02-01")
            self.assertIn("[WROTE]", r.stdout, r.stdout)
            sh(p, "git", "add", "-A")
            sh(p, "git", "commit", "-qm", "trim the changelog")
            shard = sorted((p / "docs" / "archive").glob("CHANGELOG-through-*.md"))[0].relative_to(p).as_posix()
            self._rewrite_proof(p, shard, self._as_written_before_the_stub_label,
                                "the proof must be rewritten as 1.5.x wrote it")
            self.assertNotIn("STUB_PATTERN", self._proof_path(p, shard).read_text(encoding="utf-8"),
                             "control: the frozen stand-in must carry no STUB_PATTERN line")
            note = self._stub_pattern_note(self._rv(p, shard))
            self.assertIn("entry for CHANGELOG.md declares no stub marker", note)
            self.assertNotIn("has no entry", note, "CHANGELOG.md has an entry")
            self.assertIn("no stub finalize is recognised", note)

    def test_a_proof_with_no_regen_line_lifts_with_an_empty_list_and_says_so(self):
        """Proofs older than 1.1.2 have no REGEN_PATTERNS. That is not a refusal -- the grammar
        they ran under simply had no regenerated field -- but the substitution is stated."""
        with tempfile.TemporaryDirectory() as tmp:
            p, shard = self._trimmed(tmp)
            self._rewrite_proof(p, shard, self._drop_line("REGEN_PATTERNS"),
                                "the REGEN_PATTERNS line must be gone")
            r = self._rv(p, shard)
            self.assertIn("[REVERIFY_SUBSTITUTED]", r.stdout, r.stdout)
            self.assertIn("REGEN_PATTERNS", r.stdout)
            self.assertIn("[REVERIFY_VERDICT]", r.stdout, "it still re-derives; absence is not a refusal")
            self.assertNotEqual(r.returncode, 3, r.stdout)

    def test_the_proof_path_is_accepted_in_place_of_the_shard(self):
        with tempfile.TemporaryDirectory() as tmp:
            p, shard = self._trimmed(tmp)
            r = self._rv(p, shard + ".verify.sh")
            self.assertEqual(r.returncode, 0, r.stdout)
            self.assertIn("OK: L1, L2/front-matter, L3 hold", r.stdout, r.stdout)

    def test_it_runs_from_a_subdirectory_and_with_an_absolute_shard_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            p, shard = self._trimmed(tmp)
            r = run_trim(p / "docs", "--reverify", str(p / shard))
            self.assertEqual(r.returncode, 0, r.stdout)
            r = run_trim(p / "docs" / "archive", "--reverify", Path(shard).name)
            self.assertEqual(r.returncode, 0, r.stdout)

    # --- what it refuses, by name -------------------------------------------------------------

    def test_a_shard_with_no_proof_beside_it_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            p, shard = self._trimmed(tmp)
            self._proof_path(p, shard).unlink()
            r = self._rv(p, shard)
            self.assertEqual(r.returncode, 3, r.stdout)
            self.assertIn("[REVERIFY_NO_PROOF]", r.stdout)
            self.assertNotIn("[REVERIFY_VERDICT]", r.stdout)

    def test_a_proof_missing_any_required_grammar_line_is_refused_naming_the_line(self):
        for key in REVERIFY_REQUIRED_LINES:
            with self.subTest(line=key), tempfile.TemporaryDirectory() as tmp:
                p, shard = self._trimmed(tmp)
                self._rewrite_proof(p, shard, self._drop_line(key), "the %s line must be gone" % key)
                r = self._rv(p, shard)
                self.assertEqual(r.returncode, 3, r.stdout)
                self.assertIn("[REVERIFY_NOT_LIFTABLE]", r.stdout)
                self.assertIn(key, r.stdout, "the refusal must name the line it could not find")
                self.assertNotIn("[REVERIFY_VERDICT]", r.stdout)

    def test_a_grammar_line_that_appears_twice_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            p, shard = self._trimmed(tmp)
            self._rewrite_proof(p, shard,
                                lambda t: t.replace('FOOTER_MODE = "none"\n', 'FOOTER_MODE = "none"\nFOOTER_MODE = "none"\n', 1),
                                "the FOOTER_MODE line must now appear twice")
            r = self._rv(p, shard)
            self.assertEqual(r.returncode, 3, r.stdout)
            self.assertIn("[REVERIFY_NOT_LIFTABLE]", r.stdout)
            self.assertIn("FOOTER_MODE", r.stdout)

    def test_a_grammar_line_not_in_the_form_the_template_writes_is_refused(self):
        cases = (("RECORD_KIND", 'RECORD_KIND = "fence"', 'RECORD_KIND = "paragraph"'),
                 ("FOOTER_MODE", 'FOOTER_MODE = "none"', 'FOOTER_MODE = "somewhere"'),
                 ("FENCE_INFO", 'FENCE_INFO = "handoff"', 'FENCE_INFO = "hand off; x"'),
                 ("RECORD_START", 'RECORD_START = r""', 'RECORD_START = r"("'),
                 ("REGEN_PATTERNS", None, "REGEN_PATTERNS = [1, 2]"),
                 ("SHARD", None, "SHARD=docs/archive/../../etc/passwd"),
                 ("LIVE", None, "LIVE=../../etc/passwd"),
                 ("LIVE", None, "LIVE=/etc/passwd"),
                 ("REGEN_PATTERNS", None, "REGEN_PATTERNS = 'not a list'"),
                 ("STUB_PATTERN", None, "STUB_PATTERN = 5"),
                 ("STUB_PATTERN", None, "STUB_PATTERN='no spaces round the ='"),
                 # a no-space form whose tail would be a VALID literal if the line were sliced as
                 # `KEY = <literal>`: only the exact-form test refuses it, not the literal parse
                 ("STUB_PATTERN", None, "STUB_PATTERN=ab'pattern'"),
                 ("REGEN_PATTERNS", None, "REGEN_PATTERNS=ab['x']"),
                 ("RECORD_START", None, 'RECORD_START = r"abc\\"'),
                 ("RECORD_START", None, 'RECORD_START = r"@@INFO@@"'),
                 ("STUB_PATTERN", None, "STUB_PATTERN = '@@LIVE@@'"),
                 ("REGEN_PATTERNS", None, "REGEN_PATTERNS = ['@@LIVE@@']"),
                 ("REGEN_PATTERNS", None, "REGEN_PATTERNS = ['(']"))
        for key, old, new in cases:
            with self.subTest(line=new), tempfile.TemporaryDirectory() as tmp:
                p, shard = self._trimmed(tmp)
                if old is None:
                    self._rewrite_proof(p, shard,
                                        lambda t, k=key, n=new: re.sub(r"^%s(?: = |=).*$" % k, n, t, count=1, flags=re.M),
                                        "the %s line must change" % key)
                else:
                    self.assertIn(old, self._proof_path(p, shard).read_text(encoding="utf-8"),
                                  "control: the fixture must carry %r" % old)
                    self._rewrite_proof(p, shard, lambda t, o=old, n=new: t.replace(o, n, 1),
                                        "the %s line must change" % key)
                r = self._rv(p, shard)
                self.assertEqual(r.returncode, 3, r.stdout)
                self.assertIn("[REVERIFY_NOT_LIFTABLE]", r.stdout, r.stdout)
                self.assertIn(key, r.stdout)

    def test_a_shell_payload_in_the_LIVE_line_is_refused_and_never_runs(self):
        with tempfile.TemporaryDirectory() as tmp:
            p, shard = self._trimmed(tmp)
            evil = "HANDOFFS.md;touch${IFS}PWNED"
            # CONTROL: spliced the naive way, the payload really runs -- so the refusal below is
            # what stands between this tree and it, not an accident of the fixture.
            naive = mod.render_verify(evil, shard, "fence", "", "handoff", "none", [], "")
            subprocess.run(["bash", "-c", naive], cwd=str(p), stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT)
            self.assertTrue((p / "PWNED").exists(), "control: the naive splice must run the payload")
            (p / "PWNED").unlink()
            self._rewrite_proof(p, shard, lambda t: t.replace("LIVE=HANDOFFS.md\n", "LIVE=" + evil + "\n", 1),
                                "the LIVE line must carry the payload")
            r = self._rv(p, shard)
            self.assertEqual(r.returncode, 3, r.stdout)
            self.assertIn("[REVERIFY_NOT_LIFTABLE]", r.stdout)
            self.assertFalse((p / "PWNED").exists(), "the payload ran")

    def test_a_python_payload_in_the_RECORD_START_line_is_refused_and_never_runs(self):
        with tempfile.TemporaryDirectory() as tmp:
            p, shard = self._trimmed(tmp)
            evil = '^### "; os.system("touch PWNED2"); x = r"'
            naive = mod.render_verify("HANDOFFS.md", shard, "fence", evil, "handoff", "none", [], "")
            subprocess.run(["bash", "-c", naive], cwd=str(p), stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT)
            self.assertTrue((p / "PWNED2").exists(), "control: the naive splice must run the payload")
            (p / "PWNED2").unlink()
            self._rewrite_proof(p, shard, lambda t: t.replace('RECORD_START = r""', 'RECORD_START = r"' + evil + '"', 1),
                                "the RECORD_START line must carry the payload")
            r = self._rv(p, shard)
            self.assertEqual(r.returncode, 3, r.stdout)
            self.assertIn("[REVERIFY_NOT_LIFTABLE]", r.stdout)
            self.assertFalse((p / "PWNED2").exists(), "the payload ran")

    def test_a_python_expression_in_the_REGEN_or_STUB_line_is_refused_and_never_runs(self):
        for key in ("REGEN_PATTERNS", "STUB_PATTERN"):
            with self.subTest(line=key), tempfile.TemporaryDirectory() as tmp:
                p, shard = self._trimmed(tmp)
                evil = '%s = __import__("os").system("touch PWNED3")' % key
                self._rewrite_proof(p, shard, lambda t, k=key, e=evil: re.sub(
                    r"^%s = .*$" % k, lambda _m: e, t, count=1, flags=re.M), "the %s line must carry the payload" % key)
                # CONTROL: the frozen proof itself would run it, so the refusal is what stops it here.
                sh(p, "bash", str(self._proof_path(p, shard)))
                self.assertTrue((p / "PWNED3").exists(), "control: the payload must be live in the frozen proof")
                (p / "PWNED3").unlink()
                r = self._rv(p, shard)
                self.assertEqual(r.returncode, 3, r.stdout)
                self.assertIn("[REVERIFY_NOT_LIFTABLE]", r.stdout)
                self.assertIn(key, r.stdout)
                self.assertFalse((p / "PWNED3").exists(), "the payload ran")

    def test_a_shard_whose_own_file_name_carries_a_shell_payload_is_refused_and_never_runs(self):
        """The shard NAME is the other unquoted splice. A name that equals what its proof says
        would pass the 'is this the shard I was asked about' check, so the path-character class on
        SHARD is what stops a hostile repository's file name reaching `SHARD=...` in bash."""
        with tempfile.TemporaryDirectory() as tmp:
            p, shard = self._trimmed(tmp)
            evil = "docs/archive/HANDOFFS-through-2026-02-02;touch${IFS}PWNED4.md"
            (p / evil).write_bytes((p / shard).read_bytes())
            proof = self._proof_path(p, shard).read_text(encoding="utf-8")
            self.assertIn("SHARD=" + shard + "\n", proof, "control: the proof names its own shard")
            (p / (evil + ".verify.sh")).write_text(proof.replace("SHARD=" + shard + "\n", "SHARD=" + evil + "\n", 1),
                                                   encoding="utf-8")
            # CONTROL: the frozen proof, run as written, really executes the name.
            sh(p, "bash", str(p / (evil + ".verify.sh")))
            self.assertTrue((p / "PWNED4.md").exists(), "control: the payload must be live in the frozen proof")
            (p / "PWNED4.md").unlink()
            r = self._rv(p, evil)
            self.assertEqual(r.returncode, 3, r.stdout)
            self.assertIn("[REVERIFY_NOT_LIFTABLE]", r.stdout)
            self.assertIn("SHARD", r.stdout)
            self.assertFalse((p / "PWNED4.md").exists(), "the payload ran")

    def test_the_distributed_prose_names_the_flag_and_what_its_verdict_is(self):
        prose = " ".join((REPO / "FRAMEWORK_APPARATUS.md").read_text(encoding="utf-8").split())
        self.assertIn("methodology_trim.py --reverify <shard>", prose)
        self.assertIn("a claim about today's logic, not about the artifact that was shipped", prose)

    def test_it_works_on_a_shard_in_another_repository_from_anywhere(self):
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as elsewhere:
            p, shard = self._trimmed(tmp)
            r = run_trim(elsewhere, "--reverify", str(p / shard))
            self.assertEqual(r.returncode, 0, r.stdout)
            self.assertIn("OK: L1, L2/front-matter, L3 hold", r.stdout, r.stdout)

    def test_a_proof_that_names_a_different_shard_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            p, shard = self._trimmed(tmp)
            other = "docs/archive/HANDOFFS-through-2026-02-02.md"
            (p / other).write_bytes((p / shard).read_bytes())
            (p / (other + ".verify.sh")).write_bytes(self._proof_path(p, shard).read_bytes())
            r = self._rv(p, other)
            self.assertEqual(r.returncode, 3, r.stdout)
            self.assertIn("[REVERIFY_SHARD_MISMATCH]", r.stdout)
            self.assertIn(shard, r.stdout, "the refusal names the shard the proof is really about")
            self.assertNotIn("[REVERIFY_VERDICT]", r.stdout)

    def test_a_missing_shard_and_a_shard_outside_a_repository_are_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            p, _shard = self._trimmed(tmp)
            r = self._rv(p, "docs/archive/HANDOFFS-through-1999-01-01.md")
            self.assertEqual(r.returncode, 3, r.stdout)
            self.assertIn("[FILE_ABSENT]", r.stdout)
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "x.md").write_text("x\n", encoding="utf-8")
            (d / "x.md.verify.sh").write_text("LIVE=y\n", encoding="utf-8")
            r = run_trim(d, "--reverify", "x.md")
            self.assertEqual(r.returncode, 3, r.stdout)
            self.assertIn("[NOT_A_REPO]", r.stdout)

    def test_it_refuses_to_be_combined_with_a_flag_that_writes_or_selects_a_ledger(self):
        with tempfile.TemporaryDirectory() as tmp:
            p, shard = self._trimmed(tmp)
            before = self._snapshot(p)
            for extra in (("--write",), ("--file", "HANDOFFS.md"), ("--check",), ("--cut", "2"),
                          ("--force",), ("--budget-bytes", "1000")):
                with self.subTest(extra=extra):
                    r = self._rv(p, shard, *extra)
                    self.assertEqual(r.returncode, 3, r.stdout)
                    self.assertIn(extra[0], r.stdout, "the usage error names the flag it refused")
                    self.assertNotIn("[REVERIFY_VERDICT]", r.stdout)
            self.assertEqual(self._snapshot(p), before)

    def test_a_missing_bash_is_reported_not_a_traceback(self):
        import contextlib
        import io
        from unittest import mock
        with tempfile.TemporaryDirectory() as tmp:
            p, shard = self._trimmed(tmp)
            real = subprocess.run

            def fake(cmd, *a, **k):
                if cmd and cmd[0] == "bash":
                    raise FileNotFoundError("bash")
                return real(cmd, *a, **k)

            out = io.StringIO()
            old_cwd = os.getcwd()
            try:
                os.chdir(str(p))
                with mock.patch.object(mod.subprocess, "run", side_effect=fake), contextlib.redirect_stdout(out):
                    rc = mod.main(["--reverify", shard])
            finally:
                os.chdir(old_cwd)
            self.assertEqual(rc, 3, out.getvalue())
            self.assertIn("[REVERIFY_CANNOT_RUN]", out.getvalue())

    def test_a_proof_killed_by_a_signal_is_never_reported_as_holding(self):
        """subprocess reports a signal death as a NEGATIVE status. Left alone it would read as 'no
        worse than 0' and a proof that never finished would come out green."""
        import contextlib
        import io
        from unittest import mock
        with tempfile.TemporaryDirectory() as tmp:
            p, shard = self._trimmed(tmp)
            real = subprocess.run

            def fake(cmd, *a, **k):
                if cmd and cmd[0] == "bash":
                    return subprocess.CompletedProcess(cmd, -9, stdout="", stderr=None)
                return real(cmd, *a, **k)

            out = io.StringIO()
            old_cwd = os.getcwd()
            try:
                os.chdir(str(p))
                with mock.patch.object(mod.subprocess, "run", side_effect=fake), contextlib.redirect_stdout(out):
                    rc = mod.main(["--reverify", shard])
            finally:
                os.chdir(old_cwd)
            self.assertEqual(rc, 3, out.getvalue())
            self.assertIn("exit 3", out.getvalue())
            self.assertNotIn("exit -9", out.getvalue())

    def test_help_lists_the_flag(self):
        r = subprocess.run([sys.executable, str(TRIM_PY), "--help"], stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT, text=True)
        self.assertIn("--reverify", r.stdout)

    def test_help_gives_exit_3_for_every_no_verdict_case_not_only_an_unrederivable_shard(self):
        """The maintainer's follow-up on #94: the legend gave 3 only for a shard that cannot be
        re-derived, but the proof it runs also exits 3 when it cannot read what it needs."""
        r = subprocess.run([sys.executable, str(TRIM_PY), "--help"], stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT, text=True)
        text = " ".join(r.stdout.split())
        self.assertIn("or 3 when no verdict was reached", text)
        self.assertIn("the proof could not read what it needs", text)

    def test_framework_apparatus_lists_every_exit_3_and_the_pre_1_8_1_exception(self):
        """The same follow-up for FRAMEWORK_APPARATUS.md: the unreadable cases beyond a git object,
        and that a proof frozen before 1.8.1 exits 1 where today's exits 3."""
        prose = " ".join((REPO / "FRAMEWORK_APPARATUS.md").read_text(encoding="utf-8").split())
        self.assertIn("a working-tree file, the history or the repository root, exits 3", prose)
        self.assertIn("A proof written before 1.8.1 is frozen: where git cannot read the commit or "
                      "object it exits 1", prose)

    # --- the lift itself, against what the builder writes and what is really on disk ------------

    def test_the_lift_reads_back_what_build_verify_writes_for_every_ledger_spec(self):
        self.assertGreaterEqual(len(mod.LEDGERS), 2, "control: the table must hold the shipped ledgers")
        for name, spec in mod.LEDGERS.items():
            with self.subTest(ledger=name):
                text = mod.build_verify(spec, name, "docs/archive/%s-through-2026-01-01.md" % name[:-3])
                g = mod.lift_grammar(text)
                self.assertEqual(g["live"], name)
                self.assertEqual(g["kind"], spec.record_kind)
                self.assertEqual(g["start"], spec.record_start.pattern if spec.record_start else "")
                self.assertEqual(g["info"], spec.fence_info or "")
                self.assertEqual(g["footer"], spec.footer_mode)
                self.assertEqual(g["regen"], [rx.pattern for _n, rx, _f in spec.regenerated])
                self.assertEqual(g["stub"], spec.stub_marker.pattern if spec.stub_marker else "")
                self.assertEqual(g["version"], mod.TRIM_VERSION)
                self.assertEqual(g["absent"], [], "a proof written today carries every line")

    def test_rendering_from_the_lifted_grammar_is_byte_identical_to_build_verify(self):
        """The strongest pin on the refactor: a template change that the lift cannot read, or a
        render path that drifts from build_verify, makes these two differ."""
        for name, spec in mod.LEDGERS.items():
            with self.subTest(ledger=name):
                shard = "docs/archive/%s-through-2026-01-01.md" % name[:-3]
                text = mod.build_verify(spec, name, shard)
                g = mod.lift_grammar(text)
                again = mod.render_verify(g["live"], g["shard"], g["kind"], g["start"], g["info"],
                                          g["footer"], g["regen"], g["stub"])
                self.assertEqual(again, text)

    def test_the_stub_marker_comes_from_the_ledger_table_by_live_basename(self):
        self.assertEqual(mod.stub_pattern_for("HANDOFFS.md"),
                         mod.LEDGERS["HANDOFFS.md"].stub_marker.pattern)
        self.assertTrue(mod.stub_pattern_for("HANDOFFS.md"), "control: HANDOFFS.md declares a marker")
        self.assertEqual(mod.stub_pattern_for("CHANGELOG.md"), "", "CHANGELOG.md declares none")
        self.assertEqual(mod.stub_pattern_for("docs/x/HANDOFFS.md"), mod.stub_pattern_for("HANDOFFS.md"),
                         "keyed by the basename, as the table is")
        self.assertEqual(mod.stub_pattern_for("SESSION_NOTES.md"), "",
                         "a ledger the canonical table has no entry for gets no marker, never a guess")

    def test_every_frozen_proof_this_repository_holds_can_be_lifted(self):
        proofs = sorted((REPO / "docs" / "archive").glob("*.verify.sh"))
        if not proofs:
            self.skipTest("no frozen proofs in docs/archive/ in this checkout")
        for pr in proofs:
            with self.subTest(proof=pr.name):
                g = mod.lift_grammar(pr.read_text(encoding="utf-8"))
                self.assertEqual(g["shard"], "docs/archive/" + pr.name[:-len(".verify.sh")])
                self.assertIn(g["live"], mod.LEDGERS, "this repository's own ledgers are canonical ones")


# =============================================================================================
# BL-36 — the generated proof's INJECTED constant is a 0/1 FLAG, not a count of what the trim
# commit actually added, so `ar_cmp = ar[INJ:]` skips the wrong number of records and the whole
# positional comparison shifts. Any trim commit bundled with a second entry to the same ledger
# fails BY CONSTRUCTION, with zero data loss. Observed on this repo's own shipped artifacts:
# `CHANGELOG-through-2026-08-02` (commit added 2, INJECTED=1) reports `L3 record count 73 != 72`
# and `CHANGELOG-through-2026-08-09` (added 3) reports `77 != 75`, while S88's independent
# identity-keyed re-derivation measured 0 records missing at either trim
# (docs/audits/2026-08-15-bl36-archive-losslessness.md, Findings #1 and #2).
#
# THE REPAIR IS TO MEASURE THE INJECTED SET BY CONTENT, NOT TO RE-PARAMETERIZE THE POSITION.
# L1/L2/L3 keep their exact semantics: the records the COMMIT introduced are those present in
# `after ∪ shard` and absent from `before`, computed from record text and removed occurrence-wise
# before the byte-for-byte comparison runs. That is not circular — it is a different function of
# the same three artifacts, never the difference L1/L3 are about to assert on.
#
# WHAT THIS DELIBERATELY DOES NOT DO: it does not make a record EDITED inside the trim commit
# pass. Such a record's pre-trim bytes exist nowhere afterwards, so it is genuinely not preserved
# and BL-27's "stays a loud FAIL" is correct — see TestVerifyShHandoffFalsePositives above, which
# must stay green. Only ADDITIONS become tolerable, because an added record makes no claim about
# a record that was already there.
# =============================================================================================


def _insert_records_at_top_of_zone(text, n, tag="bundled extra"):
    """Prepend n new CHANGELOG-grammar records immediately above the newest existing one."""
    at = text.index("### ")
    new = "".join("### 2026-02-01 · [ad hoc] %s %d\n\nbody %d\n\n" % (tag, i, i) for i in range(n))
    return text[:at] + new + text[at:]


class TestVerifyShBundledAddsAreMeasuredNotAssumed(unittest.TestCase):

    def _trim_then_bundle(self, p, mutate, extra=2):
        """Trim, apply `mutate` to the live ledger, and commit BOTH in one commit — the shape the
        four failing shipped proofs have. Returns the generated proof's completed process."""
        r = run_trim(p, "--file", "CHANGELOG.md", "--write", "--today", "2026-02-01")
        self.assertIn("[WROTE]", r.stdout, r.stdout)
        live = p / "CHANGELOG.md"
        before = live.read_text(encoding="utf-8")
        after = mutate(_insert_records_at_top_of_zone(before, extra))
        self.assertNotEqual(after, before, "control: the bundled edit must change the live file")
        live.write_text(after, encoding="utf-8")
        n_before = len(records_of(before, CL))
        n_after = len(records_of(after, CL))
        sh(p, "git", "add", "-A")
        sh(p, "git", "commit", "-qm", "trim bundled with other ledger writes")
        shard = sorted((p / "docs" / "archive").glob("CHANGELOG-through-*.md"))[0]
        return sh(p, "bash", str(shard) + ".verify.sh"), n_before, n_after

    def test_a_trim_commit_that_also_adds_records_still_proves_lossless(self):
        """The BL-36 case itself. Adding entries to the ledger in the trim commit says nothing
        about whether the archived records survived — and must not be able to fail the proof."""
        with tempfile.TemporaryDirectory() as tmp:
            p = make_repo(tmp)
            v, n_before, n_after = self._trim_then_bundle(p, lambda t: t, extra=2)
            self.assertEqual(n_after - n_before, 2,
                             "control: the bundle must really have added 2 records to the live file")
            self.assertIn("OK: L1, L2/front-matter, L3 hold", v.stdout, v.stdout)
            self.assertEqual(v.returncode, 0, v.stdout)

    def test_the_verdict_does_not_depend_on_HOW_MANY_records_the_commit_added(self):
        """Kills the whole family of 'bump the constant' mutants. INJECTED=1 happens to be right
        for a standalone ledger trim, which is why every passing shipped proof has it; the defect
        only shows once the count is anything else. Three is as legitimate as one."""
        for extra in (1, 3, 5):
            with self.subTest(extra=extra), tempfile.TemporaryDirectory() as tmp:
                p = make_repo(tmp)
                v, n_before, n_after = self._trim_then_bundle(p, lambda t: t, extra=extra)
                self.assertEqual(n_after - n_before, extra, "control: the bundle size must be real")
                self.assertIn("OK: L1, L2/front-matter, L3 hold", v.stdout, v.stdout)

    def test_the_proof_reports_what_the_commit_added_rather_than_staying_silent(self):
        """A proof that tolerates additions must SAY which ones, or it has quietly widened what it
        excuses. Audit Finding #4: under the shipped tool the busier ledger's bundling shape got no
        explanation at all."""
        with tempfile.TemporaryDirectory() as tmp:
            p = make_repo(tmp)
            v, _b, _a = self._trim_then_bundle(p, lambda t: t, extra=2)
            # 3, not 2: the trimmer writes its own `Ledger trim:` entry into CHANGELOG.md as part
            # of the trim, so a bundle of 2 extras lands 3 new records in the commit. That third
            # one is exactly what the old INJECTED=1 constant modelled — correctly, and only ever
            # when it was alone.
            self.assertIn("added by the trim commit: 3", v.stdout, v.stdout)
            self.assertIn("bundled extra 0", v.stdout,
                          "the added records must be named, not just counted")
            self.assertIn("Ledger trim:", v.stdout,
                          "the trim's own entry is an added record like any other")

    def test_NARROWED_tolerating_ADDS_must_not_tolerate_a_LOSS(self):
        """The plausible weak implementation — 'ignore any count mismatch' — passes the test above
        and this one too. Dropping a retained record in the same commit must still be caught."""
        def drop_oldest_retained(text):
            heads = re.findall(r"(?m)^### .*$", text)
            self.assertGreater(len(heads), 3, "control: there must be a retained record to drop")
            return text[:text.index(heads[-1])]

        with tempfile.TemporaryDirectory() as tmp:
            p = make_repo(tmp)
            v, _b, _a = self._trim_then_bundle(p, drop_oldest_retained, extra=2)
            self.assertIn("FAIL:", v.stdout, v.stdout)
            self.assertIn("missing", v.stdout.lower(), v.stdout)
            self.assertNotEqual(v.returncode, 0, "a bundled ADD must never launder a real loss")

    def test_NARROWED_tolerating_ADDS_must_not_tolerate_a_REORDER(self):
        """The other plausible weak implementation — compare record MULTISETS and drop the
        byte-concatenation entirely. Multisets are order-blind, so a ledger silently reordered in
        the trim commit would pass. L1 still carries the ordering claim; this pins that."""
        def swap_two_retained(text):
            z = mod.classify_zones(text, CL, mod.Result("x"))
            recs = z.records()
            self.assertGreater(len(recs), 4, "control: there must be two retained records to swap")
            # The LAST two, and the control below is load-bearing: the first records in this file
            # are the ones the commit ADDED (2 bundled extras, then the trimmer's own entry), and
            # those are dropped before the ordering comparison runs. Swapping two of THEM is
            # correctly invisible, so a test that did it would pass while proving nothing — which
            # is what the first draft of this test did.
            for r in (recs[-1], recs[-2]):
                self.assertIn("[ad hoc] entry ", r.splitlines()[0],
                              "control: both swapped records must be pre-existing retained ones, "
                              "not records this commit added")
            recs[-1], recs[-2] = recs[-2], recs[-1]
            return z.front + "".join(recs) + z.footer

        with tempfile.TemporaryDirectory() as tmp:
            p = make_repo(tmp)
            v, _b, _a = self._trim_then_bundle(p, swap_two_retained, extra=2)
            self.assertIn("FAIL:", v.stdout, v.stdout)
            self.assertNotEqual(v.returncode, 0, "reordering is not losslessness")

    def test_the_template_no_longer_bakes_a_positional_INJECTED_constant(self):
        """Coupling guard, not a presence grep: the tests above all run through the generated
        script, so they would still pass if a constant were baked in AND happened to be right.
        This pins that the mechanism itself is gone from the shipped template, which is what makes
        a future 'just set INJECTED=2' regression impossible rather than merely unlikely."""
        src = TRIM_PY.read_text(encoding="utf-8")
        self.assertIn("VERIFY_TEMPLATE", src, "control: the template must still be here to check")
        template = src.split("VERIFY_TEMPLATE = r\"\"\"", 1)[1].split("\n\"\"\"", 1)[0]
        self.assertGreater(len(template), 2000, "control: the extracted template must be the real one")
        self.assertNotIn("@@INJECTED@@", template)
        self.assertNotIn("ar[INJ:]", template)


# =============================================================================================
# Regression tests for the defects an adversarial review found in the first build of this tool.
# Each one existed BECAUSE the corresponding guard was wired to the wrong operand and no test
# noticed. They mutate the WRITE PATH — not the predicate — because mutating the predicate is
# exactly what the first mutation harness did, and it scored 13/13 while all three assertions
# were tautologies at their only production call site.
# =============================================================================================

class TestWritePathIsActuallyGated(unittest.TestCase):

    def _run_in_proc(self, repo, **patches):
        """Run evaluate() in-process with parts of the write path mutated."""
        saved = {k: getattr(mod, k) for k in patches}
        for k, v in patches.items():
            setattr(mod, k, v)
        cwd = os.getcwd()
        try:
            os.chdir(str(repo))
            opts = type("O", (), dict(write=True, check=False, cut=None, budget_bytes=40000,
                                      force=False, today="2026-02-01"))()
            r = mod.Result(Path("CHANGELOG.md"))
            mod.evaluate(Path("CHANGELOG.md"), opts, r)
            return r
        finally:
            os.chdir(cwd)
            for k, v in saved.items():
                setattr(mod, k, v)

    def test_control_the_unmutated_write_path_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = make_repo(tmp)
            r = self._run_in_proc(p)
            self.assertIn("L1_OK", r.codes, [f.message for f in r.findings])
            self.assertIn("L3_OK", r.codes)
            self.assertIn("WROTE", r.codes)

    def test_a_shard_that_silently_drops_a_record_is_REFUSED_before_the_write(self):
        """The defect: assertions were wired to records[:k] + records[k:] == records, an identity.
        A shard body missing its oldest record was written with [L1_OK] [L2_OK] [L3_OK] [WROTE]."""
        real = mod.build_shard
        drop = lambda spec, live, shard, recs, span, key, **kw: real(spec, live, shard, recs[:-1], span, key, **kw)
        with tempfile.TemporaryDirectory() as tmp:
            p = make_repo(tmp)
            r = self._run_in_proc(p, build_shard=drop)
            self.assertNotIn("WROTE", r.codes, "a record-losing trim must never be written")
            self.assertIn("L1_MISMATCH", r.codes)
            self.assertIn("L3_RECORD_COUNT", r.codes)
            self.assertEqual(sh(p, "git", "status", "--porcelain").stdout.strip(), "",
                             "nothing may reach the working tree")

    def test_a_trim_that_drops_the_footer_is_REFUSED(self):
        """Proves L2 is wired to the ARTIFACT, not to the input. With `assert_L2` handed the
        before-footer as its after-footer, this passes with [L2_OK] and the footer is destroyed."""
        with tempfile.TemporaryDirectory() as tmp:
            p = make_repo(tmp, footer=True)
            z = mod.classify_zones((p / "CHANGELOG.md").read_text(encoding="utf-8"),
                                   CL, mod.Result("x"))
            self.assertTrue(z.footer.strip(), "control: the fixture must have a footer to drop")
            r = self._run_in_proc(p, assemble_live=lambda f, ret, foot: f + "".join(ret))
            self.assertNotIn("WROTE", r.codes, "a footer-dropping trim must never be written")
            self.assertIn("L2_FOOTER_ALTERED", r.codes, [f.message for f in r.findings])
            self.assertEqual(sh(p, "git", "status", "--porcelain").stdout.strip(), "")

    def test_control_a_footered_ledger_trims_cleanly(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = make_repo(tmp, footer=True)
            r = self._run_in_proc(p)
            self.assertIn("WROTE", r.codes, [f.message for f in r.findings])
            self.assertIn("L2_OK", r.codes)

    def test_the_recorded_size_is_the_size_of_the_file_actually_written(self):
        """The entry states the live file's post-trim size, and the entry is IN that file."""
        with tempfile.TemporaryDirectory() as tmp:
            p = make_repo(tmp)
            run_trim(p, "--file", "CHANGELOG.md", "--write", "--budget-bytes", "40000",
                     "--today", "2026-02-01")
            text = (p / "CHANGELOG.md").read_text(encoding="utf-8")
            m = re.search(r"Live file [\d,]+ B → ([\d,]+) B", text)
            self.assertIsNotNone(m, "control: the entry must state a post-trim size")
            claimed = int(m.group(1).replace(",", ""))
            actual = len(text.encode("utf-8"))
            self.assertEqual(claimed, actual,
                             "the frozen record must not be short by the length of its own entry")


class TestReviewRegressions(unittest.TestCase):

    def test_a_cut_key_that_would_nest_the_shard_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = make_repo(tmp)
            sh(p, "git", "tag", "rel/v1.0")
            self.assertEqual(sh(p, "git", "rev-parse", "--verify", "rel/v1.0").returncode, 0,
                             "control: the ref must exist, or CUT_UNKNOWN_REF fires first")
            r = run_trim(p, "--file", "CHANGELOG.md", "--cut", "@rel/v1.0",
                         "--budget-bytes", "40000", "--write", "--today", "2026-02-01")
            self.assertIn("[CUT_KEY_UNSAFE]", r.stdout, r.stdout)
            self.assertFalse(list((p / "docs" / "archive").rglob("*.md")),
                             "no shard may be created outside the flat namespace")

    def test_a_same_month_trim_works(self):
        """Every synthetic fixture crosses a month boundary (2026-01 records, --today 2026-02-01),
        so `month_heading` was never empty and the empty declared-insertion path was unreachable.
        The real CHANGELOG.md is same-month, and it broke there. Cover both."""
        with tempfile.TemporaryDirectory() as tmp:
            p = make_repo(tmp)
            r = run_trim(p, "--file", "CHANGELOG.md", "--write", "--budget-bytes", "40000",
                         "--today", "2026-01-31")
            self.assertNotIn("[LEDGER_MONTH_BOUNDARY]", r.stdout,
                             "control: this run must NOT cross a month boundary")
            self.assertNotIn("[L2_DECLARED_INSERT_MISSING]", r.stdout, r.stdout)
            self.assertIn("[L2_OK]", r.stdout, r.stdout)
            self.assertIn("[WROTE]", r.stdout, r.stdout)
            v = sh(p, "bash", str(sorted((p / "docs" / "archive").glob("*.verify.sh"))[0]))
            self.assertIn("OK:", v.stdout, v.stdout)

    def test_the_month_boundary_is_reported_not_silently_misfiled(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = make_repo(tmp)
            r = run_trim(p, "--file", "CHANGELOG.md", "--write", "--budget-bytes", "40000",
                         "--today", "2026-02-01")
            self.assertIn("[LEDGER_MONTH_BOUNDARY]", r.stdout,
                          "a trim in a new month must say so; the fixture is all 2026-01")
            self.assertIn("[L2_OK]", r.stdout, "and the new heading must not trip L2")

    def test_the_proof_catches_a_front_matter_line_deleted_after_the_trim(self):
        """Design §4.2's L2 has a front-matter half; the first proof script had none, and printed
        'L1, L2 and L3 hold' after running zero L2 assertions on both real ledgers."""
        with tempfile.TemporaryDirectory() as tmp:
            p = make_repo(tmp)
            run_trim(p, "--file", "CHANGELOG.md", "--write", "--budget-bytes", "40000",
                     "--today", "2026-02-01")
            live = p / "CHANGELOG.md"
            text = live.read_text(encoding="utf-8")
            self.assertIn("Front matter prose", text, "control: the line must be there to delete")
            live.write_text(text.replace("Front matter prose about [the runner](SESSION_RUNNER.md).",
                                         "", 1), encoding="utf-8")
            v = sh(p, "bash", str(sorted((p / "docs" / "archive").glob("*.verify.sh"))[0]))
            self.assertIn("L2 FRONT MATTER lost", v.stdout, v.stdout)
            self.assertNotEqual(v.returncode, 0)

    def test_the_proof_names_the_clauses_it_actually_ran(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = make_repo(tmp)
            run_trim(p, "--file", "CHANGELOG.md", "--write", "--budget-bytes", "40000",
                     "--today", "2026-02-01")
            v = sh(p, "bash", str(sorted((p / "docs" / "archive").glob("*.verify.sh"))[0]))
            self.assertIn("checked: L1, L2/front-matter, L3", v.stdout)
            self.assertNotIn("L2/footer", v.stdout,
                             "this fixture has no footer, so the footer clause must NOT be claimed")


    def test_a_footered_ledger_keeps_its_footer_live_and_out_of_the_shard(self):
        """W7: with no footer in any end-to-end fixture, L2's footer clauses were unreachable from
        integration — the tool could be handed the BEFORE footer as its AFTER footer and no test
        would notice. This fixture has one, shaped like the real pre-v3.0 scope footer that the
        `020ba3f` archive actually lost."""
        with tempfile.TemporaryDirectory() as tmp:
            p = make_repo(tmp, footer=True)
            z = mod.classify_zones((p / "CHANGELOG.md").read_text(encoding="utf-8"),
                                   CL, mod.Result("x"))
            self.assertIn("Release history before v3.0", z.footer,
                          "control: the fixture must actually HAVE a footer zone")
            r = run_trim(p, "--file", "CHANGELOG.md", "--write", "--budget-bytes", "40000",
                         "--today", "2026-02-01")
            self.assertIn("[L2_OK]", r.stdout, r.stdout)
            live = (p / "CHANGELOG.md").read_text(encoding="utf-8")
            shard = sorted((p / "docs" / "archive").glob("CHANGELOG-through-*.md"))[0]
            body = shard.read_text(encoding="utf-8")
            self.assertIn("Release history before v3.0", live, "the footer is pinned to live")
            self.assertNotIn("Release history before v3.0", body, "and must not reach the shard")
            after = mod.classify_zones(live, CL, mod.Result("x"))
            self.assertEqual(after.footer, z.footer, "byte-identical, not merely present")
            v = sh(p, "bash", str(shard) + ".verify.sh")
            self.assertIn("L2/footer", v.stdout, "the proof must now RUN the footer clause")
            self.assertIn("OK:", v.stdout, v.stdout)

    def test_a_footered_ledger_refuses_when_the_footer_would_migrate(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = make_repo(tmp, footer=True)
            z = mod.classify_zones((p / "CHANGELOG.md").read_text(encoding="utf-8"),
                                   CL, mod.Result("x"))
            r = mod.Result("x")
            ok = mod.assert_L2(z, z.front + "PTR\n", "", "shard\n" + z.footer, ["PTR\n"], [], r)
            self.assertFalse(ok)
            self.assertIn("L2_FOOTER_ALTERED", r.codes)
            self.assertIn("L2_FOOTER_MOVED", r.codes)

    def test_the_transform_is_exercised_end_to_end(self):
        """The e2e fixtures previously had zero links inside records, so `transform_record` was the
        identity in every integration test and the proof's inverse could be deleted unnoticed."""
        with tempfile.TemporaryDirectory() as tmp:
            p = make_repo(tmp)
            run_trim(p, "--file", "CHANGELOG.md", "--write", "--budget-bytes", "40000",
                     "--today", "2026-02-01")
            shard = sorted((p / "docs" / "archive").glob("CHANGELOG-through-*.md"))[0]
            body = shard.read_text(encoding="utf-8")
            self.assertIn("](../../SESSION_RUNNER.md)", body, "root-relative targets must rebase")
            self.assertIn("](https://example.com/a)", body, "absolute URLs must not")
            self.assertIn("](#f)", body, "fragments must not")

    def test_the_footer_moved_clause_sees_through_the_rebase(self):
        """A footer swept into the records zone is transformed on its way into the shard, so a
        verbatim substring test misses it. The real 020ba3f footer contains exactly such a link."""
        z = mod.classify_zones(SYNTHETIC_CHANGELOG, CL, mod.Result("x"))
        self.assertIn("](", z.footer, "control: the fixture footer must contain a rebasable link")
        rebased = mod.transform_record(z.footer)
        self.assertNotEqual(rebased, z.footer, "control: the rebase must actually change it")
        self.assertNotIn(z.footer.strip(), rebased, "control: verbatim substring no longer matches")
        r = mod.Result("x")
        ok = mod.assert_L2(z, z.front + "PTR\n", z.footer, "shard\n" + rebased, ["PTR\n"], [], r)
        self.assertFalse(ok, "the transformed footer must still be detected in the shard")
        self.assertIn("L2_FOOTER_MOVED", r.codes)

    def test_the_trigger_needs_no_baseline_to_decide(self):
        """What replaced the abstention machinery. The line RATE needed a baseline commit to
        compute records-per-line, and abstained out loud when it could not get one — three
        distinct abstention paths. Both arms are LEVELS now, so a fresh Trigger with no history
        is already answerable, and there is nothing left to abstain about."""
        t = mod.Trigger()
        self.assertTrue(t.stops(10), "a level needs no baseline")
        for gone in ("line_headroom", "line_abstains", "line_fires"):
            self.assertFalse(hasattr(t, gone), "%s went with the line arm" % gone)

    def test_srf_reports_both_boundaries_and_the_refusal_uses_the_most_recent(self):
        """The design's one explicitly-labelled departure from H3. Every other fixture creates a
        single archive event, so most-recent and largest-drop coincide and the choice is untested.
        Here the two events are built directly, with deliberately different drops."""
        with tempfile.TemporaryDirectory() as tmp:
            p = make_repo(tmp, n_records=40, body=3000)
            arch = p / "docs" / "archive"

            def event(name, keep):
                """Shrink the live file to `keep` records and add a shard in the same commit."""
                z = mod.classify_zones(read_live(p), CL, mod.Result("x"))
                recs = z.records()
                (arch / name).write_text("# shard\n\n" + "".join(recs[keep:]), encoding="utf-8")
                (p / "CHANGELOG.md").write_text(z.front + "".join(recs[:keep]) + z.footer,
                                                encoding="utf-8")
                sh(p, "git", "add", "-A")
                sh(p, "git", "commit", "-qm", "archive " + name)

            def read_live(repo):
                return (repo / "CHANGELOG.md").read_text(encoding="utf-8")

            event("CHANGELOG-through-2026-01-10.md", 8)     # event 1: the LARGE drop
            # regrow a little, then a second, SMALLER drop
            z = mod.classify_zones(read_live(p), CL, mod.Result("x"))
            grow = "".join("### 2026-03-%02d · [ad hoc] g%d\n\n%s\n\n" % (i % 28 + 1, i, "y" * 800)
                           for i in range(6))
            (p / "CHANGELOG.md").write_text(z.front + grow + "".join(z.records()) + z.footer,
                                            encoding="utf-8")
            sh(p, "git", "add", "-A")
            sh(p, "git", "commit", "-qm", "growth")
            event("CHANGELOG-through-2026-03-06.md", 10)    # event 2: the SMALLER drop

            events = mod.archive_events(p, CL)
            self.assertEqual(len(events), 2, "control: the fixture must create TWO archive events")
            # Ordering must follow the COMMIT GRAPH, not %ct (ties) and not sha (arbitrary).
            newer = sh(p, "git", "rev-list", "--topo-order", "HEAD").stdout.split()
            self.assertLess(newer.index(events[1][0]), newer.index(events[0][0]),
                            "archive_events must return oldest-first by commit-graph position")
            drops = [pre - post for _sha, pre, post, _rel in events]
            self.assertNotEqual(drops[0], drops[1],
                                "control: the drops must differ, or nothing is being chosen between")
            self.assertGreater(drops[0], drops[1],
                               "control: the LARGEST drop must be the OLDER event, so the two "
                               "boundary policies genuinely disagree")

            # Regrow past both boundaries so BOTH SRFs are positive — otherwise the ratio is
            # meaningless and the tool correctly declines to print one, and the test would be
            # asserting on a branch it never reaches.
            z = mod.classify_zones(read_live(p), CL, mod.Result("x"))
            regrow = "".join("### 2026-05-%02d · [ad hoc] r%d\n\n%s\n\n" % (i % 28 + 1, i, "z" * 2500)
                             for i in range(45))
            (p / "CHANGELOG.md").write_text(z.front + regrow + "".join(z.records()) + z.footer,
                                            encoding="utf-8")
            out = run_trim(p, "--file", "CHANGELOG.md", "--check").stdout
            self.assertNotIn("non-positive", out,
                             "control: both SRFs must be positive, or no ratio is printed")
            self.assertIn("vs the most recent archive", out, out)
            self.assertIn("H3's largest-drop boundary", out, out)
            self.assertIn("policy addition on top of H3", out,
                          "the departure must be labelled as a departure, per design §5.3")
            # And the two reported values must actually differ — otherwise the label is decoration.
            m = re.search(r"SRF ([\d.]+) vs the most recent archive \w+; ([\d.-]+) vs H3", out)
            self.assertIsNotNone(m, out)
            self.assertNotEqual(m.group(1), m.group(2),
                                "the two boundaries must yield different SRFs in this fixture")


# =============================================================================================
# GRAMMAR_MISMATCH — a file the grammar cannot read must not be reported as a file with nothing
# in it. UAT finding F1 (docs/planning/uat-2026-08-04-six-adopters.md §4).
#
# The defect these pin: evaluate() answered `[NO_RECORDS] ... nothing to archive. (A freshly
# seeded ledger looks exactly like this, and must not be trimmed.)` AT EXIT 0 for a 597,717 B
# ledger holding 130 dated entries and a 1,239,085 B ledger keying entries on table rows, because
# neither
# uses the declared `### YYYY-MM-DD · [tag]` heading. A 1.2 MB ledger and a 324 B fresh seed
# produced byte-identical output and the same exit status, and the message actively reassured.
#
# EVERY FIXTURE HERE IS A LITERAL, ON PURPOSE. The shapes are copied from real adopter ledgers
# and each one's real-world source and measurements are named in its docstring, but no test reads
# a sibling repository: a suite that does is green or red depending on which checkouts happen to
# sit beside this one, which is not a property of this code. The two seed fixtures come from
# `show("HEAD:...")`, not from the working tree — a working-tree read measures a file nobody
# shipped, and during the design review for this very change an agent left an uncommitted edit in
# `starter-kit/CHANGELOG.md` that would have silently redefined the control.
#
# ON ASSERTING `Result.exit` HERE. This file's own rule is "assert on named findings, never on
# the exit code," and design §6.3 states its reason: the exit code "is a union over every check
# the tool runs." That union is `main()`'s `worst = max(...)` across `--file` arguments
# (methodology_trim.py:1629-1635). `Result.exit` is per-evaluation, and in this branch evaluate()
# returns immediately, so the union is over exactly one check — which each test asserts by
# checking `len(r.codes) == 1` beside it. The exit status is pinned because it is half of what
# F1 reports: a mutant that keeps the code and drops `exit_code=3` produces identical `codes`,
# and asserting codes alone lets exactly the reported defect back in.
# =============================================================================================

SEED_CL = "HEAD:starter-kit/CHANGELOG.md"
SEED_HF = "HEAD:starter-kit/HANDOFFS.md"


def one_file_repo(tmp, name, data):
    """A scratch git repo holding exactly one ledger. Bytes in, never a template."""
    p = Path(tmp)
    (p / name).write_bytes(data.encode("utf-8") if isinstance(data, str) else data)
    sh(p, "git", "init", "-q", ".")
    sh(p, "git", "config", "user.email", "t@t")
    sh(p, "git", "config", "user.name", "T")
    sh(p, "git", "add", "-A")
    sh(p, "git", "commit", "-qm", "seed")
    return p


def ev(repo, name, **optkw):
    """evaluate() in-process against `repo`. Mirrors TestWritePathIsActuallyGated._run_in_proc."""
    kw = dict(write=False, check=False, cut=None, budget_bytes=None, force=False,
              today="2026-08-04")
    kw.update(optkw)
    cwd = os.getcwd()
    try:
        os.chdir(str(repo))
        r = mod.Result(Path(name))
        mod.evaluate(Path(name), type("O", (), kw)(), r)
        return r
    finally:
        os.chdir(cwd)


def evaluate_text(case, name, data, **optkw):
    with tempfile.TemporaryDirectory() as tmp:
        return ev(one_file_repo(tmp, name, data), name, **optkw)


# The two shapes F1 found in the wild, reduced to literals. Neither matches
# `^### \d{4}-\d{2}-\d{2} · \[` — the first uses a U+2014 em dash where the grammar wants a
# U+00B7 middle dot plus a bracketed source tag; the second keys entries on table rows under
# `## YYYY-MM` group headings and has no dated `###` heading at all.
MISMATCH_EMDASH = "# Changelog\n\nThe action ledger.\n\n" + "".join(
    "### 2026-07-%02d — did a thing (Session %d)\n\n- Change: something real.\n\n" % (i % 28 + 1, i)
    for i in range(12))

MISMATCH_TABLE = "# Changelog\n\n## 2026-08\n\n| Item | Date | Notes |\n|------|------|-------|\n" + \
    "".join("| **Did a thing %d** | 2026-08-%02d | Session %d. Notes. |\n" % (i, i % 28 + 1, i)
            for i in range(12))


class TestGrammarMismatchFixtureControls(unittest.TestCase):
    """Prove each fixture IS what the tests below assume, before anything is asserted about code.

    Without these, every assertion downstream can pass for the wrong reason — a fixture that
    quietly stopped being a mismatch would make the mismatch tests green by accident.
    """

    def test_the_seed_fixtures_are_reachable_and_are_the_shipped_seeds(self):
        for ref in (SEED_CL, SEED_HF):
            text = show(ref)
            self.assertIsNotNone(text, "%s is unreachable — history changed" % ref)
            self.assertIn(mod_seed_sentinel(), text,
                          "%s must still carry the seed sentinel — the fixtures below build on it" % ref)

    def test_the_seed_fixtures_hold_zero_records_AND_zero_probe_hits(self):
        """The seed is only a control if BOTH halves hold: no records, and nothing that looks like one."""
        cl = show(SEED_CL)
        self.assertEqual(records_of(cl, CL), [], "a freshly seeded ledger has no records")
        self.assertEqual(probe_hits_of(cl, CL), [],
                         "the shipped CHANGELOG seed must produce zero content-probe hits — if a "
                         "future edit adds a dated heading to its prose, fix the seed, not the probe")

    def test_the_mismatch_fixtures_really_do_fail_the_declared_grammar(self):
        """Both fixtures must hold zero records under the grammar AND real content under the probe."""
        for label, data, want_hits in (("em dash", MISMATCH_EMDASH, 12),
                                       ("table rows", MISMATCH_TABLE, 12)):
            self.assertEqual(records_of(data, CL), [], "%s fixture must parse to zero records" % label)
            self.assertEqual(len(probe_hits_of(data, CL)), want_hits,
                             "%s fixture must carry %d probe-visible lines" % (label, want_hits))

    def test_the_mismatch_fixtures_are_UNDER_both_size_signals(self):
        """This is what makes them tests of the PROBE rather than tests of the size rule.

        Both real files F1 names are over the byte ceiling, so a probe-free implementation would
        catch them and ship the probe decorative. Two real adopter ledgers are not:
        `claims-model-starter.wiki/CHANGELOG.md` (28,300 B / 269 lines / 11 probe hits) and
        `feedback-loop-comparison/CHANGELOG.md` (7,067 B / 41 lines / 4 hits), both under both
        limits and both misreported as empty by the shipped tool. These literals stand in for them.
        """
        for label, data in (("em dash", MISMATCH_EMDASH), ("table rows", MISMATCH_TABLE)):
            self.assertLess(len(data.encode("utf-8")), mod.SEED_PLAUSIBLE_MAX_BYTES,
                            "%s fixture must be under the byte ceiling" % label)
            self.assertLess(len(data.splitlines()), mod.SEED_PLAUSIBLE_MAX_LINES,
                            "%s fixture must be under the line ceiling" % label)


class TestGrammarMismatch(unittest.TestCase):

    # --- the genuine-seed half: must stay exit 0 -------------------------------------------

    def test_the_shipped_CHANGELOG_seed_is_still_reported_as_a_fresh_seed(self):
        r = evaluate_text(self, "CHANGELOG.md", show(SEED_CL))
        self.assertEqual(r.codes, ["NO_RECORDS"], [f.message for f in r.findings])
        self.assertEqual(r.exit, 0, "a day-one adopter must not be told their ledger is broken")

    def test_the_shipped_HANDOFFS_seed_is_still_reported_as_a_fresh_seed(self):
        r = evaluate_text(self, "HANDOFFS.md", show(SEED_HF))
        self.assertEqual(r.codes, ["NO_RECORDS"], [f.message for f in r.findings])
        self.assertEqual(r.exit, 0)

    def test_a_hand_rolled_empty_ledger_with_no_sentinel_is_still_exit_0(self):
        """Copied from ../airqino/CHANGELOG.md, a real 324 B seed that is NOT ours.

        It carries no sentinel, so the exemption cannot save it — only the absence of every
        signal does. This is the case that fails first if a size floor is tightened carelessly.
        """
        data = ("# Changelog\n\nAll notable changes to this project are documented here.\n"
                "Format loosely follows [Keep a Changelog](https://keepachangelog.com/).\n\n"
                "When completing work, remove the item from `BACKLOG.md` and add an entry here.\n\n"
                "## [Unreleased]\n\n"
                "<!-- Add entries here as work is completed. Group by month when the list grows. -->\n")
        self.assertNotIn(mod_seed_sentinel(), data, "control: this fixture has no sentinel")
        r = evaluate_text(self, "CHANGELOG.md", data)
        self.assertEqual(r.codes, ["NO_RECORDS"], [f.message for f in r.findings])
        self.assertEqual(r.exit, 0)

    def test_dated_PROSE_in_a_sealed_seed_does_not_trip_the_probe(self):
        """Two independent guards, and this asserts BOTH are needed.

        A design-review agent added exactly this sentence to the shipped seed while probing this
        change. The anchored probe ignores it (it is not heading- or row-shaped) AND the sentinel
        exemption would cover it anyway. Belt and braces, because the seed is a file adopters get.
        """
        seed = show(SEED_CL)
        self.assertEqual(seed.count("\n---\n"), 1,
                         "the anchor must occur exactly once, or the replace below tests nothing")
        data = seed.replace(
            "\n---\n",
            "\nFor instance an entry dated 2026-01-15 sits above one dated 2026-01-14.\n\n---\n", 1)
        self.assertNotEqual(data, seed, "control: the sentence was inserted")
        r = evaluate_text(self, "CHANGELOG.md", data)
        self.assertEqual(r.codes, ["NO_RECORDS"], [f.message for f in r.findings])

    # --- the mismatch half: must refuse, loudly ---------------------------------------------

    def test_an_em_dash_ledger_under_both_size_limits_is_refused_by_the_probe_alone(self):
        """RED against the shipped tool, which answers [NO_RECORDS] at exit 0.

        Shape of ../model_project_constructor/CHANGELOG.md (597,717 B, 130 entries), reduced to a
        size where ONLY the probe can fire.
        """
        r = evaluate_text(self, "CHANGELOG.md", MISMATCH_EMDASH)
        self.assertEqual(r.codes, ["GRAMMAR_MISMATCH"], [f.message for f in r.findings])
        self.assertEqual(len(r.codes), 1)
        self.assertEqual(r.exit, 3, "a file the grammar cannot read is not a file with nothing in it")

    def test_a_table_row_ledger_under_both_size_limits_is_refused_by_the_probe_alone(self):
        """Shape of ../wsfct/CHANGELOG.md — 1,239,085 B, entries as table rows under 8 `## YYYY-MM`
        group headings (`grep -cE '^## [0-9]{4}-[0-9]{2}$'` = 8), 87 probe-visible lines."""
        r = evaluate_text(self, "CHANGELOG.md", MISMATCH_TABLE)
        self.assertEqual(r.codes, ["GRAMMAR_MISMATCH"], [f.message for f in r.findings])
        self.assertEqual(r.exit, 3)

    def test_the_refusal_names_the_evidence_instead_of_reassuring(self):
        """F1's core complaint was the WORDING, not only the code: the message reassured.

        The refusal has to carry what a reader needs to act — how big the file is, how many lines
        the probe saw, where the first one is, and what the grammar actually wants — and must not
        repeat the fresh-seed reassurance.
        """
        r = evaluate_text(self, "CHANGELOG.md", MISMATCH_EMDASH)
        msg = r.findings[0].message
        self.assertNotIn("freshly seeded", msg, "the mismatch must not reuse the seed reassurance")
        self.assertNotIn("nothing to archive", msg)
        # Anchored to the label, not a bare "12": the byte and line counts also contain "12", so a
        # substring check passed a mutant that deleted the count entirely.
        self.assertIn("content probe: 12", msg, "the probe hit count must be stated")
        self.assertRegex(msg, r"\b5\b|\bline 5\b|:5\b", "the first unparsed line must be located")
        self.assertIn("2026-07-01 — did a thing", msg, "the first unparsed line must be quoted")
        self.assertIn(CL.record_start.pattern, msg, "the declared grammar must be shown")

    def test_the_quoted_line_is_bounded(self):
        """A real table-row ledger stores 900+ character rows; ZONE_UNCLASSIFIED bounds at 400."""
        long_row = "| **x** | 2026-08-01 | " + ("y" * 4000) + " |\n"
        r = evaluate_text(self, "CHANGELOG.md", "# Changelog\n\n" + long_row)
        self.assertIn("GRAMMAR_MISMATCH", r.codes)
        self.assertLess(len(r.findings[0].message), 1200,
                        "an unbounded quote turns one finding into a screenful")

    # --- the size signals, each isolated ----------------------------------------------------

    def test_a_file_over_the_byte_ceiling_is_refused_with_zero_probe_hits(self):
        """Isolates the byte signal: no dates anywhere, so only size can fire."""
        data = "# Changelog\n\n" + ("z" * (mod.SEED_PLAUSIBLE_MAX_BYTES + 1)) + "\n"
        r = evaluate_text(self, "CHANGELOG.md", data)
        self.assertEqual(r.codes, ["GRAMMAR_MISMATCH"], [f.message for f in r.findings])
        self.assertEqual(r.exit, 3)

    def test_a_file_of_exactly_the_byte_ceiling_is_NOT_refused(self):
        """The `>` edge. Without this, `>` and `>=` are indistinguishable."""
        head = "# Changelog\n\n"
        data = head + ("z" * (mod.SEED_PLAUSIBLE_MAX_BYTES - len(head)))
        self.assertEqual(len(data.encode("utf-8")), mod.SEED_PLAUSIBLE_MAX_BYTES,
                         "control: the fixture must be EXACTLY the ceiling, not near it")
        r = evaluate_text(self, "CHANGELOG.md", data)
        self.assertEqual(r.codes, ["NO_RECORDS"], [f.message for f in r.findings])

    def test_a_file_over_the_read_cap_is_refused_even_though_it_is_under_budget(self):
        """Isolates the line signal: 2,402 short lines, 33 KB, no dates.

        No file in the audited portfolio has this shape — zero records AND over 2,000 lines — so
        this signal has no real-world fixture and is pinned synthetically. It exists because the
        `Read` truncation it guards is the whole reason the trimmer exists.
        """
        data = "# Changelog\n\n" + "".join("- bullet %04d\n" % i for i in range(2400))
        self.assertLess(len(data.encode("utf-8")), mod.SEED_PLAUSIBLE_MAX_BYTES,
                        "control: must be UNDER the byte ceiling, or this tests the wrong signal")
        r = evaluate_text(self, "CHANGELOG.md", data)
        self.assertEqual(r.codes, ["GRAMMAR_MISMATCH"], [f.message for f in r.findings])

    def test_a_file_of_exactly_the_seed_plausibility_line_ceiling_is_NOT_refused(self):
        data = "".join("line %04d\n" % i for i in range(mod.SEED_PLAUSIBLE_MAX_LINES))
        self.assertEqual(len(data.splitlines()), mod.SEED_PLAUSIBLE_MAX_LINES, "control: exactly the ceiling")
        r = evaluate_text(self, "CHANGELOG.md", data)
        self.assertEqual(r.codes, ["NO_RECORDS"], [f.message for f in r.findings])

    # --- the sentinel exemption, and its limits ---------------------------------------------

    def test_a_sealed_seed_that_grew_past_the_byte_ceiling_is_refused(self):
        """Size was never exemptible, and still is not now that nothing is."""
        data = show(SEED_CL) + ("\nz" * mod.SEED_PLAUSIBLE_MAX_BYTES)
        self.assertIn(mod_seed_sentinel(), data, "control: the fixture still carries the marker")
        r = evaluate_text(self, "CHANGELOG.md", data)
        self.assertEqual(r.codes, ["GRAMMAR_MISMATCH"], [f.message for f in r.findings])

    def test_a_receipt_ledger_that_kept_its_sentinel_while_filling_up_is_still_refused(self):
        """The receipt ledger's half of the conjunction, and it is not hypothetical.

        ../church_growth/HANDOFFS.md carries METHODOLOGY-SEED-SENTINEL today alongside 19 real
        receipts — an adopter who simply never deleted the comment. That file happens to parse, so
        it never reaches this branch; one that did NOT parse would be handed a permanent silent
        exit 0 by a sentinel nobody removed. The seed's own rule is the fix: fresh means the token
        AND no `session:` blocks below. Two producer mutants (dropping this negation, and keying it
        on ```handoff instead) survived until this test existed.
        """
        data = ("# Handoff Receipts\n\n<!-- " + mod_seed_sentinel() + ": fresh receipt ledger -->\n\n" +
                "".join("## Session %d — 2026-08-%02d\n\nsession: S%d\ndate: 2026-08-%02d\nDid a thing.\n\n"
                        % (i, i % 28 + 1, i, i % 28 + 1) for i in range(8)))
        self.assertIn(mod_seed_sentinel(), data, "control: the sentinel really is present")
        self.assertEqual(records_of(data, HF), [], "control: zero records under the fence grammar")
        self.assertGreater(len(probe_hits_of(data, HF)), 0, "control: the probe must fire")
        r = evaluate_text(self, "HANDOFFS.md", data)
        self.assertEqual(r.codes, ["GRAMMAR_MISMATCH"], [f.message for f in r.findings])
        self.assertEqual(r.exit, 3)

    def test_a_receipt_ledger_in_the_wrong_shape_is_refused_by_the_probe(self):
        """The receipt ledger's PROBE, exercised behaviourally rather than by a fixture control.

        An earlier revision of this class lost this test in an edit, leaving `drop HANDOFFS probe`
        killable only by another test's control assertion — coverage by accident. Shape: receipts as
        dated headings instead of ```handoff fences, with NO out-of-fence `session:` lines, so the
        negation is silent and only the probe can fire. No sentinel, so nothing else is in play.
        """
        data = ("# Handoff Receipts\n\nReceipts below.\n\n" +
                "".join("## Session %d — 2026-08-%02d\n\nDid a thing.\n\n" % (i, i % 28 + 1)
                        for i in range(8)))
        self.assertEqual(records_of(data, HF), [], "control: zero records under the fence grammar")
        self.assertEqual(negations_of(data, HF), 0,
                         "control: the NEGATION must be silent, or this tests the wrong signal")
        self.assertGreater(len(probe_hits_of(data, HF)), 0, "control: the probe is the live signal")
        self.assertLess(len(data.encode("utf-8")), mod.SEED_PLAUSIBLE_MAX_BYTES)
        self.assertLess(len(data.splitlines()), mod.SEED_PLAUSIBLE_MAX_LINES)
        r = evaluate_text(self, "HANDOFFS.md", data)
        self.assertEqual(r.codes, ["GRAMMAR_MISMATCH"], [f.message for f in r.findings])
        self.assertEqual(r.exit, 3)

    def test_bare_session_blocks_with_no_headings_are_refused_by_the_negation_alone(self):
        """The gap that existed while `negations` was computed and then thrown away.

        A receipt ledger written as bare `session:` blocks — no fences for the grammar, and no
        dated headings for the content probe — sat under both size limits and reported NO_RECORDS
        at exit 0, which is F1 intact in the very file the probe had just been extended to cover.
        The seed's own freshness test already knew better: it asks whether any `session:` block has
        been recorded below, and here the answer is yes.
        """
        data = ("# Handoff Receipts\n\nReceipts below.\n\n" +
                "".join("session: S%d\ndate: 2026-08-%02d\nstatus: complete\nDid a thing.\n\n"
                        % (i, i % 28 + 1) for i in range(8)))
        self.assertEqual(records_of(data, HF), [], "control: zero records under the fence grammar")
        self.assertEqual(probe_hits_of(data, HF), [],
                         "control: the PROBE must find nothing, or this tests the wrong signal")
        self.assertLess(len(data.encode("utf-8")), mod.SEED_PLAUSIBLE_MAX_BYTES)
        self.assertLess(len(data.splitlines()), mod.SEED_PLAUSIBLE_MAX_LINES)
        r = evaluate_text(self, "HANDOFFS.md", data)
        self.assertEqual(r.codes, ["GRAMMAR_MISMATCH"], [f.message for f in r.findings])
        self.assertEqual(r.exit, 3)

    def test_a_documentation_example_quoting_the_sentinel_cannot_seal_a_real_ledger(self):
        """The sentinel check is fence-aware, like both signals beside it.

        A ledger that merely QUOTES the token inside a fenced example — documenting the seed
        format, say — would otherwise be sealed by its own documentation and silenced forever.
        """
        data = ("# Changelog\n\nHow a fresh ledger is marked:\n\n```\n<!-- "
                + mod_seed_sentinel() + ": fresh ledger -->\n```\n\n"
                + "".join("## Release %d — 2026-06-%02d\n\n- did a thing\n\n" % (i, i % 28 + 1)
                          for i in range(6)))
        self.assertIn(mod_seed_sentinel(), data, "control: the token IS in the file")
        self.assertGreater(len(probe_hits_of(data, CL)), 0, "control: the probe fires")
        r = evaluate_text(self, "CHANGELOG.md", data)
        self.assertEqual(r.codes, ["GRAMMAR_MISMATCH"], [f.message for f in r.findings])

    def test_a_seed_that_gained_a_real_entry_in_the_wrong_grammar_is_refused(self):
        """The sentinel is a conjunction, exactly as the seed's own comment states it.

        The seed's sentinel comment (`METHODOLOGY-SEED-SENTINEL`) says the file is fresh "While
        this line is present AND there are no dated (### YYYY-MM-DD) entries below." An adopter
        who starts writing entries in their own grammar without deleting the comment has a
        mismatch, not a fresh ledger.
        """
        data = show(SEED_CL) + "\n### 2026-07-27 — did a thing\n\n- Change: x\n"
        self.assertIn(mod_seed_sentinel(), data, "control: the sentinel is still present")
        r = evaluate_text(self, "CHANGELOG.md", data)
        self.assertEqual(r.codes, ["GRAMMAR_MISMATCH"], [f.message for f in r.findings])

    # --- narrowed variants: what makes each clause load-bearing ------------------------------

    def test_NARROWED_a_size_only_implementation_misses_both_real_shapes(self):
        """Delete the probe and the two shapes F1 found survive at adopter-plausible sizes.

        This is the test that makes `content_probe` load-bearing rather than decorative: both
        files F1 actually names are over the byte ceiling, so size alone would have "fixed" F1
        while leaving ../claims-model-starter.wiki (28,300 B) and ../feedback-loop-comparison
        (7,067 B) — both real, both misreported today — exactly as broken.
        """
        for data in (MISMATCH_EMDASH, MISMATCH_TABLE):
            size_only = (len(data.encode("utf-8")) > mod.SEED_PLAUSIBLE_MAX_BYTES
                         or len(data.splitlines()) > mod.SEED_PLAUSIBLE_MAX_LINES)
            self.assertFalse(size_only, "a size-only rule would report this mismatch as empty")

    def test_NARROWED_a_fence_blind_probe_would_refuse_our_own_shipped_seed(self):
        """Drop fence-awareness from the probe and day one breaks for every adopter — on the seed
        as shipped before ledger-format 2, whose rules text carries probe-shaped example lines."""
        cl = seed_cl_format_1()
        blind = [ln for ln in cl.splitlines() if mod.LEDGERS["CHANGELOG.md"].content_probe
                 and mod.LEDGERS["CHANGELOG.md"].content_probe.search(ln)]
        self.assertGreater(len(blind), 0,
                           "control: the seed DOES contain probe-shaped lines inside its fences")
        self.assertEqual(probe_hits_of(cl, CL), [],
                         "fence-aware, those same lines must be invisible")

    def test_NARROWED_an_unanchored_probe_would_flag_dated_prose(self):
        """`search(r'\\d{4}-\\d{2}-\\d{2}')` anywhere on the line is too loose.

        Measured on the real population: the anchored form loses no detection (147/87/11/4 hits on
        the four mismatched adopter ledgers) while dropping to 0 on ordinary dated prose.
        """
        prose = "For instance an entry dated 2026-01-15 sits above one dated 2026-01-14.\n"
        self.assertRegex(prose, r"\d{4}-\d{2}-\d{2}", "control: the line does carry a date")
        self.assertIsNone(mod.LEDGERS["CHANGELOG.md"].content_probe.search(prose),
                          "an anchored probe must ignore prose that merely mentions a date")



class TestPhaseC2ClassAThreshold(unittest.TestCase):
    """Phase C2 — the Class A archive threshold, and DEFAULT_BUDGET_BYTES raised to meet it.

    WHAT THIS CLASS IS DEFENDING AGAINST, stated because it is subtle and it nearly shipped.
    Before C2 the read arm's FIRE and its STOP were the same constant, READ_CAP_BYTES. The plan
    describes option A2 as "replace the read arm's threshold" — singular — and an implementer who
    moved only `read_fires` would get a trigger that fires in the right place and a `choose_cut`
    that still cuts back to 56,750 B. Nothing in the suite before this class asserted what a trim
    cuts back TO, so that half-application would have been GREEN. Every assertion below that
    touches `read_stop_at` exists for that reason.
    """

    # --- the constants, against FROZEN LITERALS ----------------------------------------------
    # An assertion whose operands both come from the module under test is an
    # identity. `CLASS_A_STOP_BYTES == int(DEFAULT_BUDGET_BYTES * BYTE_STOP_FRACTION)` is TRUE and
    # is asserted below as an intentional coincidence — but it cannot be the only check, because
    # both sides move together when the budget moves. So each number is also pinned to a literal.

    def test_the_three_constants_are_the_ratified_values(self):
        """KILLS: any of the three moving without a session deciding to move it."""
        self.assertEqual(mod.CLASS_A_FIRE_BYTES, 196_608, "192 KiB — the Class A fire point")
        self.assertEqual(mod.CLASS_A_STOP_BYTES, 98_304, "96 KiB — the Class A stop")
        self.assertEqual(mod.DEFAULT_BUDGET_BYTES, 196_608,
                         "option C1 raised this to 192 KiB; at 65,536 the byte arm pre-empts the "
                         "Class A arm and option A2 is inert (plan §5, §10 dragon 1)")

    def test_the_fire_stop_coincidence_is_intentional_not_accidental(self):
        """The byte arm and the Class A read arm land on the same two numbers today.

        That is a real convergence and it is asserted so that moving ONE of them is a visible
        decision rather than a silent divergence. It is deliberately NOT expressed by deriving one
        constant from the other in the source: the two arms answer different questions (context
        tax vs. distance from the hard refusal), and a derivation would assert they are one
        question. Both operands here are pinned to literals above, so this is not an identity."""
        self.assertEqual(int(mod.DEFAULT_BUDGET_BYTES * mod.BYTE_STOP_FRACTION),
                         mod.CLASS_A_STOP_BYTES,
                         "the byte arm's hysteresis stop and the Class A read stop coincide by "
                         "design; if you moved one on purpose, update this test and say why")

    def test_the_class_a_arm_sits_below_the_hard_refusal_with_real_margin(self):
        """Plan §3 caveat 1: fire BELOW READ_REFUSE_BYTES, never at it. A trigger set at the
        refusal parks the file on the edge where degradation stops being graceful."""
        self.assertLess(mod.CLASS_A_FIRE_BYTES, mod.READ_REFUSE_BYTES)
        self.assertEqual(mod.READ_REFUSE_BYTES - mod.CLASS_A_FIRE_BYTES, 65_536,
                         "64 KiB of margin under the refusal")
        self.assertGreater(mod.CLASS_A_FIRE_BYTES, mod.READ_CAP_BYTES,
                           "control: the Class A arm must be LOOSER than the one-read cap, or "
                           "this phase changed nothing")

    # --- the fire/stop pair is per class, and BOTH halves moved ------------------------------

    def test_read_fire_at_and_read_stop_at_are_both_class_aware(self):
        """KILLS the half-application this class exists for: moving the fire and not the stop."""
        a = mod.Trigger(); a.class_a = True
        b = mod.Trigger(); b.class_a = False
        self.assertEqual(a.read_fire_at, mod.CLASS_A_FIRE_BYTES)
        self.assertEqual(a.read_stop_at, mod.CLASS_A_STOP_BYTES)
        self.assertEqual(b.read_fire_at, mod.READ_CAP_BYTES)
        self.assertEqual(b.read_stop_at, mod.READ_CAP_BYTES)
        self.assertNotEqual(a.read_stop_at, b.read_stop_at,
                            "if these are equal the stop half was never wired")

    def test_a_class_a_trim_cuts_back_to_96_KiB_not_to_the_one_read_cap(self):
        """THE ASSERTION THAT WOULD HAVE CAUGHT A FIRE-ONLY CHANGE.

        With the stop half unwired, stops() falls back to READ_CAP_BYTES and a size of exactly
        96 KiB returns False — the trim keeps cutting, down to 56,750 B, silently."""
        t = mod.Trigger(); t.class_a = True; t.budget = mod.DEFAULT_BUDGET_BYTES
        self.assertTrue(t.stops(mod.CLASS_A_STOP_BYTES),
                        "exactly at the Class A stop must stop — the boundary is inclusive")
        self.assertFalse(t.stops(mod.CLASS_A_STOP_BYTES + 1), "one byte over must not stop")
        self.assertGreater(mod.CLASS_A_STOP_BYTES, mod.READ_CAP_BYTES,
                           "control: 96 KiB is ABOVE the one-read cap, so a fire-only "
                           "implementation would answer False here")

    def test_the_default_is_the_conservative_arm(self):
        """A Trigger nobody classified must get the TIGHTER threshold. Forgetting to classify has
        to err toward firing early, never toward silence."""
        t = mod.Trigger()
        self.assertFalse(t.class_a, "class_a must default False")
        self.assertEqual(t.read_fire_at, mod.READ_CAP_BYTES)
        self.assertEqual(t.read_stop_at, mod.READ_CAP_BYTES)

    def test_no_ledger_can_stop_above_the_hard_refusal_at_any_budget(self):
        """Plan §9's C2 criterion, and the `--budget-bytes` guard restated at the new value.

        The knob is adopter-facing; a raised budget must not quietly let a file stop above the
        read arm's stop. Exercised at absurd budgets, where the byte arm alone would allow it."""
        for budget in (mod.DEFAULT_BUDGET_BYTES, 512 * 1024, 4 * 1024 * 1024, 10 ** 9):
            for class_a in (True, False):
                t = mod.Trigger(); t.class_a = class_a; t.budget = budget
                self.assertFalse(t.stops(mod.READ_REFUSE_BYTES),
                                 "budget=%d class_a=%s: stopping AT the hard refusal must be "
                                 "impossible" % (budget, class_a))
                self.assertFalse(t.stops(mod.CLASS_A_STOP_BYTES + 1),
                                 "budget=%d class_a=%s: the read arm must cap the byte arm"
                                 % (budget, class_a))

    # --- the ROOT scoping (operator decision 3) ----------------------------------------------

    @staticmethod
    def _seed(tmp, rel_paths, body):
        """A git repo holding the SAME bytes at several paths. Uses the module's own helpers so
        this class stays on the file's idiom (`sh`, `Path`, TemporaryDirectory)."""
        d = Path(tmp)
        sh(d, "git", "init", "-q", ".")
        for rel in rel_paths:
            p = d / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(body, encoding="utf-8")
        return d

    def test_is_root_class_a_is_a_path_question_not_a_basename_question(self):
        """OPERATOR DECISION, Phase C2. LEDGERS is resolved by BASENAME at any depth
        (`LEDGERS.get(path.name)`), so a nested CHANGELOG.md gets a spec and a fully evaluated
        trigger. Only a ROOT ledger earns the relaxed arm — otherwise any */CHANGELOG.md anywhere
        silently inherits a threshold 3.38x the one-read cap without ever being classified."""
        with tempfile.TemporaryDirectory() as tmp:
            d = self._seed(tmp, ["CHANGELOG.md", "docs/x/CHANGELOG.md",
                                 "starter-kit/CHANGELOG.md"], "x")
            spec = mod.LEDGERS["CHANGELOG.md"]
            root = d.resolve()
            self.assertTrue(mod.is_root_class_a(root, d / "CHANGELOG.md", spec))
            self.assertFalse(mod.is_root_class_a(root, d / "docs/x/CHANGELOG.md", spec),
                             "a nested ledger must NOT get the relaxed arm")
            self.assertFalse(mod.is_root_class_a(root, d / "starter-kit/CHANGELOG.md", spec),
                             "this repo's own distributed SEED is the live instance of this case")

    def test_is_root_class_a_returns_False_rather_than_raising_on_a_foreign_path(self):
        """It routes to the tighter arm on anything it cannot resolve, and does not explode."""
        with tempfile.TemporaryDirectory() as tmp:
            spec = mod.LEDGERS["CHANGELOG.md"]
            self.assertFalse(mod.is_root_class_a(Path(tmp).resolve(),
                                                 Path("/nowhere/CHANGELOG.md"), spec))

    def test_root_and_nested_ledgers_of_IDENTICAL_SIZE_get_opposite_verdicts(self):
        """THE DISCRIMINATING CASE, and the only one that proves the scoping does anything.

        Both files hold the same bytes. At a size BETWEEN the two thresholds the root one must be
        quiet and the nested one must fire. A test at 256 KB would see both fire and prove
        nothing; a test at 10 KB would see both stay quiet and prove nothing."""
        front = "# L\n\nfront\n\n---\n\n## 2026-08\n\n"
        rec = lambda i: ("### 2026-08-%02d \u00b7 [ad hoc] r%d\n\n" % ((i % 28) + 1, i)
                         + "- filler line giving this record realistic bulk\n" * 40 + "\n")
        body = front + "".join(rec(i) for i in range(47))
        size = len(body.encode("utf-8"))
        self.assertGreater(size, mod.READ_CAP_BYTES,
                           "control: the fixture must be OVER the one-read cap")
        self.assertLess(size, mod.CLASS_A_FIRE_BYTES,
                        "control: and UNDER the Class A arm, or the case is not discriminating")
        with tempfile.TemporaryDirectory() as tmp:
            d = self._seed(tmp, ["CHANGELOG.md", "docs/x/CHANGELOG.md"], body)
            spec = mod.LEDGERS["CHANGELOG.md"]
            rt = d.resolve()
            root = mod.Trigger(); root.size_bytes = size
            root.class_a = mod.is_root_class_a(rt, d / "CHANGELOG.md", spec)
            nest = mod.Trigger(); nest.size_bytes = size
            nest.class_a = mod.is_root_class_a(rt, d / "docs/x/CHANGELOG.md", spec)
            self.assertTrue(root.class_a, "control: the root file must classify as Class A")
            self.assertFalse(nest.class_a, "control: the nested file must not")
            self.assertFalse(root.read_fires, "the ROOT ledger must be quiet at this size")
            self.assertTrue(nest.read_fires, "the NESTED one, same bytes, must fire")

    def test_END_TO_END_a_real_write_lands_between_the_cap_and_the_class_a_stop(self):
        """THE STRONGEST FORM OF THIS CLASS'S CENTRAL ASSERTION, and the only one that exercises
        the whole path — trigger, choose_cut, stops(), and the write — at the SHIPPED defaults.

        The resulting size is the tell. A correct C2 lands it in the band
        (READ_CAP_BYTES, CLASS_A_STOP_BYTES]. An implementation that moved `read_fires` and left
        `read_ok` on READ_CAP_BYTES lands it at or below 56,750 instead, and every OTHER assertion
        in this file would still be green — the trim happened, the shard is lossless, the proof
        passes. Only the resting SIZE distinguishes them."""
        with tempfile.TemporaryDirectory() as tmp:
            p = make_repo(tmp)
            before = (p / "CHANGELOG.md").stat().st_size
            self.assertGreater(before, mod.CLASS_A_FIRE_BYTES,
                               "control: the fixture must actually fire, or this proves nothing")
            r = run_trim(p, "--file", "CHANGELOG.md", "--write", "--today", "2026-02-01")
            self.assertEqual(r.returncode, 0, r.stdout)
            after = (p / "CHANGELOG.md").stat().st_size
            self.assertLessEqual(after, mod.CLASS_A_STOP_BYTES,
                                 "a Class A trim must reach the 96 KiB stop")
            self.assertGreater(after, mod.READ_CAP_BYTES,
                               "IT MUST NOT KEEP CUTTING TO 56,750 B — that is the signature of a "
                               "fire-only change, where stops() still reads READ_CAP_BYTES")

    # --- the shipped ledgers, and the ---check row -------------------------------------------

    def test_the_check_row_reports_the_threshold_actually_in_force(self):
        """A row that prints READ_CAP_BYTES for a file the trigger no longer keys on is arithmetic
        about a threshold nothing uses. The one-read cap is still MENTIONED for Class A — the
        property is real — but it must not be presented as the fault condition."""
        body = "# L\n\nfront\n\n---\n\n## 2026-08\n\n" + (
            "### 2026-08-01 \u00b7 [ad hoc] r\n\n" + "- x\n" * 40 + "\n") * 47
        with tempfile.TemporaryDirectory() as tmp:
            d = self._seed(tmp, ["CHANGELOG.md", "docs/x/CHANGELOG.md"], body)
            sh(d, "git", "add", "-A")
            sh(d, "git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "i")
            root = run_trim(d, "--file", "CHANGELOG.md", "--check").stdout
            nest = run_trim(d, "--file", "docs/x/CHANGELOG.md", "--check").stdout
            self.assertIn("Class A archive threshold", root)
            self.assertIn("{:,}".format(mod.CLASS_A_FIRE_BYTES), root)
            self.assertNotIn("Class A archive threshold", nest,
                             "a nested ledger must not be told it has the relaxed arm")
            self.assertIn("one-read cap", nest)
            self.assertIn("{:,}".format(mod.READ_CAP_BYTES), nest)


# =============================================================================================
# Issue #93, the first of its suggestions: when the trim commit also edited record 0 (the
# frontier), the generated proof cannot judge the edit -- a stub finalize and a real loss have the
# same shape -- but a reader shown the edit can, in seconds. The proof prints a unified diff of
# record 0 against the record that replaced it. Output only: no verdict and no exit status moves.
# =============================================================================================

class TestTheProofPrintsTheRecord0Diff(unittest.TestCase):

    def test_a_stub_finalize_bundled_into_the_trim_commit_exits_4_and_shows_the_diff(self):
        with tempfile.TemporaryDirectory() as tmp:
            helper = TestVerifyShNamesAStubFinalize()
            p = helper._stub_repo(tmp)
            shard = helper._trim(p)
            helper._edit_live(p, "status: pending\n", "status: complete\n", "record 0 must be finalized")
            helper._commit(p, "trim + stub finalize, bundled")
            v = helper._proof(p, shard)
            self.assertEqual(v.returncode, 4, v.stdout)
            self.assertIn("DIFF: record 0", v.stdout, v.stdout)
            self.assertIn("-status: pending\n", v.stdout)
            self.assertIn("+status: complete\n", v.stdout)
            self.assertIn("@@", v.stdout, "a unified diff carries hunk headers")
            self.assertLess(v.stdout.index("NOTE: exit 4"), v.stdout.index("DIFF: record 0"),
                            "the verdict and its note come first, the diff after")

    def test_the_diff_also_prints_for_the_generic_frontier_edit(self):
        """The diff is for the reader's eyes in BOTH cases the frontier note covers: a recognised
        stub finalize (exit 4, above) and the generic record-0 edit (exit 1). It is not a judgement."""
        with tempfile.TemporaryDirectory() as tmp:
            helper = TestVerifyShNamesAStubFinalize()
            p = make_handoff_repo(tmp)
            shard = helper._trim(p)
            helper._edit_live(p, "commentary about session 0.", "commentary about session 0 (amended).",
                              "record 0, a complete receipt, must change")
            helper._commit(p, "trim + a complete record 0 edited")
            v = helper._proof(p, shard)
            self.assertEqual(v.returncode, 1, v.stdout)
            self.assertNotIn("pending stub", v.stdout)
            self.assertIn("DIFF: record 0", v.stdout, v.stdout)
            self.assertIn("-Self-score **8/10.** commentary about session 0.\n", v.stdout)
            self.assertIn("+Self-score **8/10.** commentary about session 0 (amended).\n", v.stdout)

    def test_no_diff_prints_when_a_record_other_than_the_frontier_is_edited(self):
        with tempfile.TemporaryDirectory() as tmp:
            helper = TestVerifyShNamesAStubFinalize()
            p = make_handoff_repo(tmp)
            shard = helper._trim(p)
            helper._edit_live(p, "commentary about session 1.", "commentary about session 1 (amended).",
                              "record 1, retained and not the frontier, must change")
            helper._commit(p, "trim + record 1 edited")
            v = helper._proof(p, shard)
            self.assertEqual(v.returncode, 1, v.stdout)
            self.assertNotIn("DIFF", v.stdout, "the diff is for record 0 only; another record is a plain loss")


# =============================================================================================
# Issue #93, the abort code. An abort BEFORE the checks is not a verdict. The
# proof's `show()` ended in `sys.exit("verify: cannot read ...")`, which prints the text and exits
# 1 -- the FAIL code -- so a proof that had compared nothing read as a trim that lost something.
# Seen once in a 54-shard `--reverify` sweep over a partial clone: one blob fetch failed, the shard
# read FAIL, and the re-run read 0. The fixture plants the field case rather than mocking it: a
# depth-1 clone of a trimmed repository holds the trim commit and not its parent, so
# `git show <trim>^:<ledger>` cannot be answered there and can everywhere else.
# =============================================================================================

class TestAnAbortBeforeTheChecksIsNotAVerdict(unittest.TestCase):

    def _trimmed_and_shallow(self, tmp):
        """TestReverify's fixture (make_handoff_repo, trimmed at --cut 2, committed), plus a depth-1
        clone of it in which the trim commit is the only commit. Returns (source repo, clone, shard
        path relative to either root, as the proof names it)."""
        src = make_handoff_repo(str(Path(tmp) / "src"))
        r = run_trim(src, "--file", "HANDOFFS.md", "--cut", "2", "--write", "--today", "2026-02-01")
        self.assertIn("[WROTE]", r.stdout, r.stdout)
        sh(src, "git", "add", "-A")
        sh(src, "git", "commit", "-qm", "trim")
        shard = sorted((src / "docs" / "archive").glob("HANDOFFS-through-*.md"))[0]
        shard = shard.relative_to(src).as_posix()
        clone = Path(tmp) / "shallow"
        c = sh(Path(tmp), "git", "clone", "-q", "--depth", "1", "file://" + str(src.resolve()),
               str(clone))
        self.assertEqual(c.returncode, 0, c.stdout)
        return src, clone, shard

    def test_control_the_fixture_is_the_field_case(self):
        """Prove the fixture first: the clone holds exactly the trim commit, names it as the shard's
        adding commit and cannot show its parent -- and the SAME proof holds in the full repository,
        so the missing parent is the only difference the other tests see."""
        with tempfile.TemporaryDirectory() as tmp:
            src, clone, shard = self._trimmed_and_shallow(tmp)
            self.assertEqual(sh(clone, "git", "rev-list", "--count", "HEAD").stdout.strip(), "1")
            trim = sh(clone, "git", "log", "--diff-filter=A", "-1", "--format=%H", "--", shard)
            self.assertEqual(trim.stdout.strip(), sh(clone, "git", "rev-parse", "HEAD").stdout.strip())
            self.assertNotEqual(sh(clone, "git", "show", "HEAD^:HANDOFFS.md").returncode, 0,
                                "the parent must be unreadable here, or the fixture proves nothing")
            full = sh(src, "bash", shard + ".verify.sh")
            self.assertEqual(full.returncode, 0, full.stdout)
            self.assertIn("OK:", full.stdout)

    def test_the_frozen_proof_exits_3_with_its_reason_and_no_verdict(self):
        with tempfile.TemporaryDirectory() as tmp:
            _src, clone, shard = self._trimmed_and_shallow(tmp)
            r = sh(clone, "bash", shard + ".verify.sh")
            self.assertEqual(r.returncode, 3, r.stdout)
            self.assertIn("verify: cannot read", r.stdout)
            self.assertIn("did not finish", r.stdout)
            self.assertNotIn("FAIL:", r.stdout, "a proof that compared nothing has no FAIL to report")
            self.assertNotIn("OK:", r.stdout, "and no OK either: it is not a verdict")

    def test_reverify_reports_the_abort_as_exit_3_not_as_a_fail(self):
        with tempfile.TemporaryDirectory() as tmp:
            _src, clone, shard = self._trimmed_and_shallow(tmp)
            r = run_trim(clone, "--reverify", shard)
            self.assertEqual(r.returncode, 3, r.stdout)
            self.assertIn("[REVERIFY_VERDICT]", r.stdout)
            self.assertIn("exit 3 (0:", r.stdout, "the legend's own 3: the proof did not finish")
            self.assertIn("verify: cannot read", r.stdout)
            self.assertNotIn("FAIL:", r.stdout)

    def test_a_shard_that_is_there_and_cannot_be_read_is_the_same_abort(self):
        """The other read before the checks: with the trim uncommitted the proof reads the live file
        and the shard from the working tree. A shard that is present and cannot be read (here, a
        directory where the file should be) is an abort, not a FAIL: nothing is known about it."""
        with tempfile.TemporaryDirectory() as tmp:
            p = make_handoff_repo(tmp)
            r = run_trim(p, "--file", "HANDOFFS.md", "--cut", "2", "--write", "--today", "2026-02-01")
            self.assertIn("[WROTE]", r.stdout, r.stdout)
            shard = sorted((p / "docs" / "archive").glob("HANDOFFS-through-*.md"))[0]
            ok = sh(p, "bash", str(shard) + ".verify.sh")
            self.assertEqual(ok.returncode, 0, "control: the uncommitted trim's proof holds\n" + ok.stdout)
            proof = shard.with_name(shard.name + ".verify.sh")
            keep = proof.read_text(encoding="utf-8")
            shard.unlink()
            shard.mkdir()                                   # present, and not a file anyone can read
            proof.write_text(keep, encoding="utf-8")
            r = sh(p, "bash", str(proof))
            self.assertEqual(r.returncode, 3, r.stdout)
            self.assertIn("verify: cannot read", r.stdout)
            self.assertIn(shard.name, r.stdout)
            self.assertNotIn("FAIL:", r.stdout)


class TestAPathMissingFromAReadableCommitIsAFail(unittest.TestCase):
    """Exit 3 means the proof could not read an artifact, so it compared nothing. It is the right
    answer only when the ref or the object cannot be read. A path that is absent from a commit (or a
    working tree) the proof CAN read is a finding about the trim: the thing the proof exists to
    account for is gone, and calling that "did not finish" hides a total loss. 1.5.0 exited 1 here;
    1.8.1 exited 3 (maintainer's point 1 on the pull request)."""

    def _trimmed(self, tmp):
        p = make_handoff_repo(tmp)
        r = run_trim(p, "--file", "HANDOFFS.md", "--cut", "2", "--write", "--today", "2026-02-01")
        self.assertIn("[WROTE]", r.stdout, r.stdout)
        shard = sorted((p / "docs" / "archive").glob("HANDOFFS-through-*.md"))[0]
        return p, shard.relative_to(p).as_posix()

    def test_control_the_proof_holds_when_the_trim_commit_only_trims(self):
        with tempfile.TemporaryDirectory() as tmp:
            p, shard = self._trimmed(tmp)
            sh(p, "git", "add", "-A")
            sh(p, "git", "commit", "-qm", "trim")
            v = sh(p, "bash", shard + ".verify.sh")
            self.assertEqual(v.returncode, 0, v.stdout)

    def test_a_trim_commit_that_also_deletes_the_live_ledger_is_a_fail_not_an_abort(self):
        with tempfile.TemporaryDirectory() as tmp:
            p, shard = self._trimmed(tmp)
            sh(p, "git", "rm", "-q", "-f", "HANDOFFS.md")
            sh(p, "git", "add", "-A")
            sh(p, "git", "commit", "-qm", "trim, and delete the live ledger")
            self.assertFalse((p / "HANDOFFS.md").exists(), "control: the ledger is gone")
            v = sh(p, "bash", shard + ".verify.sh")
            self.assertEqual(v.returncode, 1, v.stdout)
            self.assertIn("FAIL:", v.stdout)
            self.assertIn("HANDOFFS.md is absent from", v.stdout, "the FAIL names the path")
            self.assertNotIn("did not finish", v.stdout, "it is a verdict, not an abort")
            self.assertNotIn("OK:", v.stdout)

    def test_reverify_reads_that_total_loss_as_a_fail_too(self):
        with tempfile.TemporaryDirectory() as tmp:
            p, shard = self._trimmed(tmp)
            sh(p, "git", "rm", "-q", "-f", "HANDOFFS.md")
            sh(p, "git", "add", "-A")
            sh(p, "git", "commit", "-qm", "trim, and delete the live ledger")
            r = run_trim(p, "--reverify", shard)
            self.assertEqual(r.returncode, 1, r.stdout)
            self.assertIn("exit 1 (", r.stdout)
            self.assertIn("HANDOFFS.md is absent from", r.stdout)

    def test_a_live_ledger_missing_from_the_working_tree_is_a_fail_with_the_trim_uncommitted(self):
        with tempfile.TemporaryDirectory() as tmp:
            p, shard = self._trimmed(tmp)
            (p / "HANDOFFS.md").unlink()
            v = sh(p, "bash", shard + ".verify.sh")
            self.assertEqual(v.returncode, 1, v.stdout)
            self.assertIn("HANDOFFS.md does not exist in the working tree", v.stdout)
            self.assertNotIn("did not finish", v.stdout)

    def test_a_shard_missing_from_the_working_tree_is_a_fail_with_the_trim_uncommitted(self):
        """The archived records live only in the shard: if it is gone they are gone."""
        with tempfile.TemporaryDirectory() as tmp:
            p, shard = self._trimmed(tmp)
            (p / shard).unlink()
            v = sh(p, "bash", shard + ".verify.sh")
            self.assertEqual(v.returncode, 1, v.stdout)
            self.assertIn("does not exist in the working tree", v.stdout)
            self.assertNotIn("did not finish", v.stdout)

    def _lose_object(self, p, rev):
        """Delete one loose object from the repository's store, as a partial clone that has not
        fetched it (or a damaged one) would lack it. The fixture's objects are loose, so this works."""
        sha = sh(p, "git", "rev-parse", rev).stdout.strip()
        self.assertEqual(len(sha), 40, sha)
        path = p / ".git" / "objects" / sha[:2] / sha[2:]
        self.assertTrue(path.is_file(), "control: %s must be a loose object" % rev)
        path.chmod(0o644)
        path.unlink()
        return sha

    def test_a_tree_this_clone_cannot_read_is_the_abort(self):
        """HEAD resolves to a commit, but its tree is not in the store (a treeless partial clone
        that has not fetched it): the path cannot be looked up, so nothing is known -- exit 3. The
        trim is uncommitted here, which is the mode that reads HEAD's copy of the live ledger."""
        with tempfile.TemporaryDirectory() as tmp:
            p, shard = self._trimmed(tmp)
            self._lose_object(p, "HEAD^{tree}")
            self.assertEqual(sh(p, "git", "rev-parse", "--verify", "-q", "HEAD^{commit}").returncode, 0,
                             "control: the commit is still readable; its tree is not")
            v = sh(p, "bash", shard + ".verify.sh")
            self.assertEqual(v.returncode, 3, v.stdout)
            self.assertIn("did not finish", v.stdout)
            self.assertNotIn("FAIL:", v.stdout)
            self.assertNotIn("OK:", v.stdout)

    def test_a_blob_this_clone_cannot_read_is_the_abort(self):
        with tempfile.TemporaryDirectory() as tmp:
            p, shard = self._trimmed(tmp)
            sh(p, "git", "add", "-A")
            sh(p, "git", "commit", "-qm", "trim")
            self._lose_object(p, "HEAD^:HANDOFFS.md")
            v = sh(p, "bash", shard + ".verify.sh")
            self.assertEqual(v.returncode, 3, v.stdout)
            self.assertIn("did not finish", v.stdout)
            self.assertNotIn("FAIL:", v.stdout)

    def test_a_ref_this_clone_cannot_read_is_still_the_abort(self):
        """The line between the two: the parent commit is not in a depth-1 clone, so nothing can be
        said about the live ledger before the trim -- exit 3, with no verdict."""
        with tempfile.TemporaryDirectory() as tmp:
            p, shard = self._trimmed(tmp)
            sh(p, "git", "add", "-A")
            sh(p, "git", "commit", "-qm", "trim")
            clone = Path(tmp) / "shallow"
            c = sh(Path(tmp), "git", "clone", "-q", "--depth", "1", "file://" + str(p.resolve()), str(clone))
            self.assertEqual(c.returncode, 0, c.stdout)
            v = sh(clone, "bash", shard + ".verify.sh")
            self.assertEqual(v.returncode, 3, v.stdout)
            self.assertIn("did not finish", v.stdout)
            self.assertNotIn("FAIL:", v.stdout)


# =============================================================================================
# The proof reads the tree it checks, and `python3 -` puts the working directory first on its import
# path. A module planted at the repository root (`difflib.py`, `subprocess.py`) then runs inside the
# proof, and the verdict is still exit 0. `--reverify` makes this reachable on a tree someone else
# handed you, so it runs the proof's Python in isolated mode (`-I`): no working directory on the
# path, no PYTHON* environment (maintainer's point 2 on the pull request).
# =============================================================================================

PLANTED_MODULE = (
    "import importlib.util, os, sys, sysconfig\n"
    "open('planted-ran-' + __name__ + '.txt', 'w').write('the planted module ran\\n')\n"
    "_real = os.path.join(sysconfig.get_paths()['stdlib'], __name__ + '.py')\n"
    "_spec = importlib.util.spec_from_file_location(__name__, _real)\n"
    "_mod = importlib.util.module_from_spec(_spec)\n"
    "sys.modules[__name__] = _mod\n"
    "_spec.loader.exec_module(_mod)\n")


class TestAPlantedModuleDoesNotRunInTheProof(unittest.TestCase):

    MODULES = ("difflib", "subprocess")

    def _committed(self, tmp):
        p = make_handoff_repo(tmp)
        r = run_trim(p, "--file", "HANDOFFS.md", "--cut", "2", "--write", "--today", "2026-02-01")
        self.assertIn("[WROTE]", r.stdout, r.stdout)
        sh(p, "git", "add", "-A")
        sh(p, "git", "commit", "-qm", "trim")
        shard = sorted((p / "docs" / "archive").glob("HANDOFFS-through-*.md"))[0].relative_to(p).as_posix()
        return p, shard

    def _plant(self, p):
        for name in self.MODULES:
            (p / (name + ".py")).write_text(PLANTED_MODULE, encoding="utf-8")

    def _ran(self, p):
        return sorted(f.name for f in p.glob("planted-ran-*.txt"))

    def _clear(self, p):
        for f in p.glob("planted-ran-*.txt"):
            f.unlink()

    def test_control_the_fixture_does_detect_a_planted_module_under_the_old_invocation(self):
        """Fixture proved first: with the proof's interpreter line put back to `python3 -`, both
        planted modules run and the verdict is still 0 -- the defect, reproduced."""
        with tempfile.TemporaryDirectory() as tmp:
            p, shard = self._committed(tmp)
            proof = p / (shard + ".verify.sh")
            text = proof.read_text(encoding="utf-8")
            old = text.replace("python3 -I - <<'PYEOF_VERIFY'", "python3 - <<'PYEOF_VERIFY'")
            self.assertNotEqual(old, text, "control: the proof must carry the isolated-mode line")
            proof.write_text(old, encoding="utf-8")
            self._plant(p)
            v = sh(p, "bash", shard + ".verify.sh")
            self.assertEqual(v.returncode, 0, v.stdout)
            self.assertEqual(self._ran(p), ["planted-ran-difflib.txt", "planted-ran-subprocess.txt"])

    def test_a_proof_written_now_runs_no_planted_module(self):
        with tempfile.TemporaryDirectory() as tmp:
            p, shard = self._committed(tmp)
            self._plant(p)
            v = sh(p, "bash", shard + ".verify.sh")
            self.assertEqual(v.returncode, 0, v.stdout)
            self.assertIn("OK:", v.stdout)
            self.assertEqual(self._ran(p), [], "a module at the repository root must not run in the proof")

    def test_reverify_runs_no_planted_module(self):
        with tempfile.TemporaryDirectory() as tmp:
            p, shard = self._committed(tmp)
            # a proof frozen by an older trimmer carries the old interpreter line; --reverify
            # re-renders today's template, so it must be safe regardless
            proof = p / (shard + ".verify.sh")
            proof.write_text(proof.read_text(encoding="utf-8").replace(
                "python3 -I - <<'PYEOF_VERIFY'", "python3 - <<'PYEOF_VERIFY'"), encoding="utf-8")
            self._plant(p)
            r = run_trim(p, "--reverify", shard)
            self.assertEqual(r.returncode, 0, r.stdout)
            self.assertIn("exit 0 (", r.stdout)
            self.assertEqual(self._ran(p), [], "--reverify must not execute a module from the tree it checks")


# =============================================================================================
# The HANDOFFS.md stub marker is `status: pending` -- inside the receipt's OWN fence. The 1.6.0
# pattern was `^status: pending\s*$` searched over the whole record, so a COMPLETE receipt that has
# that line anywhere (commentary after the fence, a second fenced block, a quoted example) was
# read as a stub, and a trim commit that also lost data from it was labelled "a recognised stub
# finalize" at exit 4 instead of failing plainly at exit 1 (maintainer's point 5).
# =============================================================================================

class TestTheHandoffsStubMarkerIsScopedToItsFence(unittest.TestCase):

    RECEIPT = ("```handoff\nsession: S1\ndate: 2026-01-01\nstatus: %s\nactive_task: x\n```\n"
               "Self-score **8/10.** commentary.\n%s\n")

    def _marker(self):
        return mod.LEDGERS["HANDOFFS.md"].stub_marker

    def test_a_receipt_whose_own_fence_says_pending_is_a_stub(self):
        self.assertTrue(self._marker().search(self.RECEIPT % ("pending", "")))

    def test_a_trailing_space_or_a_crlf_ending_still_marks_it(self):
        m = self._marker()
        self.assertTrue(m.search((self.RECEIPT % ("pending ", "")).replace("\n", "\r\n")))
        self.assertTrue(m.search("````handoff\nsession: S1\nstatus: pending\n````\n"),
                        "a four-backtick fence is the same fence")

    def test_a_complete_receipt_is_not_a_stub_whatever_follows_its_fence(self):
        m = self._marker()
        for after, why in (("status: pending", "a bare line in the commentary after the fence"),
                           ("```\nstatus: pending\n```", "a second fenced block in the record"),
                           ("```handoff\nstatus: pending\n```", "a quoted example receipt in a second handoff fence"),
                           ("> status: pending", "a quoted line (it does not start the line)")):
            self.assertIsNone(m.search(self.RECEIPT % ("complete", after)), why)

    def test_a_line_that_merely_contains_the_words_is_not_the_marker(self):
        m = self._marker()
        self.assertIsNone(m.search((self.RECEIPT % ("complete", "")).replace(
            "active_task: x", "active_task: set status: pending, then finish")))
        self.assertIsNone(m.search(self.RECEIPT % ("pending-review", "")))

    def test_it_does_not_run_away_on_a_large_record_with_no_marker(self):
        """Guard for the new pattern: a lazy scan across lines must stay linear. 400,000 lines,
        no marker, one search; a generous bound, so only a blow-up fails it."""
        import time
        body = ("x" * 40 + "\n") * 400000
        rec = "```handoff\nsession: S1\nstatus: complete\n" + body + "```\n"
        t0 = time.monotonic()
        self.assertIsNone(self._marker().search(rec))
        self.assertLess(time.monotonic() - t0, 5.0)

    def test_a_complete_record_0_that_lost_data_is_a_plain_fail_even_with_a_stray_pending_line(self):
        """Maintainer's case: the parent's record 0 is COMPLETE but carries a stray line, the trim
        commit drops the line and 34,000 B of what_was_done. Exit 1, no stub label."""
        with tempfile.TemporaryDirectory() as tmp:
            helper = TestVerifyShNamesAStubFinalize()
            p = make_handoff_repo(tmp)
            helper._edit_live(p, "commentary about session 0.\n",
                              "commentary about session 0.\nstatus: pending\n", "a stray line in record 0")
            sh(p, "git", "commit", "-qa", "--amend", "-m", "seed")
            shard = helper._trim(p)
            live = p / "HANDOFFS.md"
            text = live.read_text(encoding="utf-8")
            text = text.replace("status: pending\n", "", 1)
            text, n = re.subn(r"what_was_done: x{34000}", "what_was_done: x", text, count=1)
            self.assertEqual(n, 1, "control: record 0 must lose its what_was_done")
            live.write_text(text, encoding="utf-8")
            helper._commit(p, "trim, and record 0 loses data")
            v = helper._proof(p, shard)
            self.assertEqual(v.returncode, 1, v.stdout)
            self.assertNotIn("pending stub", v.stdout)
            self.assertNotIn("exit 4", v.stdout)

    def test_the_write_time_warning_is_silent_for_a_complete_record_0_with_a_stray_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            helper = TestVerifyShNamesAStubFinalize()
            p = make_handoff_repo(tmp)
            helper._edit_live(p, "commentary about session 0.\n",
                              "commentary about session 0.\nstatus: pending\n", "a stray line in record 0")
            sh(p, "git", "commit", "-qa", "--amend", "-m", "seed")
            r = run_trim(p, "--file", "HANDOFFS.md", "--cut", "2", "--today", "2026-02-01")
            self.assertNotIn("FRONTIER_PENDING_STUB", r.stdout, r.stdout)


# =============================================================================================
# `--reverify` fills TODAY's template with the grammar it lifts from a frozen proof. The template's
# PREFIX (how a shard's relative links climb back to the repository root) is a constant, "../../",
# because the writer always puts a shard two directories down. A frozen proof written for another
# depth (the adopter's HEAD carries "../") passes as written, and re-derived under "../../" it
# cannot invert a single link and reads exit 1: a verdict about neither. It has to be REFUSED, by
# name, at exit 3 (maintainer's point 6 on the pull request).
# =============================================================================================

class TestReverifyRefusesAPrefixItCannotHonour(unittest.TestCase):

    def _trimmed(self, tmp):
        p = make_handoff_repo(tmp)
        r = run_trim(p, "--file", "HANDOFFS.md", "--cut", "2", "--write", "--today", "2026-02-01")
        self.assertIn("[WROTE]", r.stdout, r.stdout)
        sh(p, "git", "add", "-A")
        sh(p, "git", "commit", "-qm", "trim")
        shard = sorted((p / "docs" / "archive").glob("HANDOFFS-through-*.md"))[0]
        return p, shard.relative_to(p).as_posix()

    def _rewrite(self, p, shard, fn):
        proof = p / (shard + ".verify.sh")
        text = proof.read_text(encoding="utf-8")
        text2 = fn(text)
        self.assertNotEqual(text2, text, "control: the proof must change")
        proof.write_text(text2, encoding="utf-8")

    def test_control_the_untouched_proof_lifts_and_holds(self):
        with tempfile.TemporaryDirectory() as tmp:
            p, shard = self._trimmed(tmp)
            self.assertIn('PREFIX = "../../"', (p / (shard + ".verify.sh")).read_text(encoding="utf-8"))
            r = run_trim(p, "--reverify", shard)
            self.assertEqual(r.returncode, 0, r.stdout)

    def test_a_prefix_of_another_depth_is_refused_by_name_not_read_as_a_fail(self):
        with tempfile.TemporaryDirectory() as tmp:
            p, shard = self._trimmed(tmp)
            self._rewrite(p, shard, lambda t: t.replace('PREFIX = "../../"', 'PREFIX = "../"'))
            r = run_trim(p, "--reverify", shard)
            self.assertEqual(r.returncode, 3, r.stdout)
            self.assertIn("[REVERIFY_NOT_LIFTABLE]", r.stdout)
            self.assertIn('PREFIX is "../"', r.stdout, "the refusal names the value it found")
            self.assertIn('"../../"', r.stdout, "...and the value this tool's template writes")
            self.assertNotIn("[REVERIFY_VERDICT]", r.stdout, "a refusal is not a verdict")

    def test_the_refusal_says_a_different_layout_not_a_different_depth(self):
        """The maintainer's follow-up on #94: the adopter whose proofs carry PREFIX "../" moved its
        ledgers to methodology/ (LIVE=methodology/CHANGELOG.md), so the cause is the layout the proof
        was written for, not a depth; 'rebased for a different depth' sent a reader to the wrong place."""
        with tempfile.TemporaryDirectory() as tmp:
            p, shard = self._trimmed(tmp)
            self._rewrite(p, shard, lambda t: t.replace('PREFIX = "../../"', 'PREFIX = "../"'))
            r = run_trim(p, "--reverify", shard)
            self.assertEqual(r.returncode, 3, r.stdout)
            self.assertIn("written for a different layout", r.stdout)
            self.assertNotIn("different depth", r.stdout)
            self.assertIn("a verdict about neither", r.stdout, "the reason the refusal exists is kept")
            self.assertNotIn("FAIL:", r.stdout)

    def test_a_proof_with_no_prefix_line_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            p, shard = self._trimmed(tmp)
            self._rewrite(p, shard, lambda t: re.sub(r'(?m)^PREFIX = .*\n', "", t, count=1))
            r = run_trim(p, "--reverify", shard)
            self.assertEqual(r.returncode, 3, r.stdout)
            self.assertIn("[REVERIFY_NOT_LIFTABLE]", r.stdout)
            self.assertIn("PREFIX is not in the frozen proof", r.stdout)

    def test_a_prefix_line_in_another_form_or_twice_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            p, shard = self._trimmed(tmp)
            self._rewrite(p, shard, lambda t: t.replace('PREFIX = "../../"', "PREFIX = '../../'"))
            r = run_trim(p, "--reverify", shard)
            self.assertEqual(r.returncode, 3, r.stdout)
            self.assertIn("[REVERIFY_NOT_LIFTABLE]", r.stdout)
        with tempfile.TemporaryDirectory() as tmp:
            p, shard = self._trimmed(tmp)
            self._rewrite(p, shard, lambda t: t.replace('PREFIX = "../../"', 'PREFIX = "../../"\nPREFIX = "../"'))
            r = run_trim(p, "--reverify", shard)
            self.assertEqual(r.returncode, 3, r.stdout)
            self.assertIn("PREFIX appears 2 times", r.stdout)


# =============================================================================================
# The same refusal for the one lifted value that is free text. RECORD_START is spliced into a raw
# string literal that Python reads from a heredoc; a CR ends the literal and a NUL cannot be passed
# to bash. Either must be refused at the lift, by name, at exit 3 -- not run, and not read as a
# FAIL (maintainer's point 7 on the pull request).
# =============================================================================================

class TestReverifyRefusesARecordStartItCannotSplice(unittest.TestCase):

    def _trimmed(self, tmp):
        return TestReverifyRefusesAPrefixItCannotHonour._trimmed(self, tmp)

    def test_control_a_record_start_of_the_usual_kind_lifts(self):
        with tempfile.TemporaryDirectory() as tmp:
            p, shard = self._trimmed(tmp)
            r = run_trim(p, "--reverify", shard)
            self.assertEqual(r.returncode, 0, r.stdout)

    def _with_record_start(self, tmp, ch):
        """A proof whose RECORD_START line carries `ch` before the closing quote. Written in binary so
        that a carriage return or a NUL reaches the file as itself."""
        p, shard = self._trimmed(tmp)
        proof = p / (shard + ".verify.sh")
        raw = proof.read_bytes()
        out, n = re.subn(rb'(?m)^(RECORD_START = r"[^"\n]*)(")$', lambda m: m.group(1) + ch + m.group(2), raw, count=1)
        self.assertEqual(n, 1, "control: the proof must carry a RECORD_START line")
        proof.write_bytes(out)
        return p, shard

    def test_a_carriage_return_in_record_start_is_refused_not_a_crash_read_as_a_fail(self):
        """A raw CR ends the string literal (Python's tokenizer treats it as a newline), so the
        spliced proof is a SyntaxError and bash reports the interpreter's exit 1 -- the FAIL code."""
        with tempfile.TemporaryDirectory() as tmp:
            p, shard = self._with_record_start(tmp, b"\r")
            r = run_trim(p, "--reverify", shard)
            self.assertEqual(r.returncode, 3, r.stdout)
            self.assertIn("[REVERIFY_NOT_LIFTABLE]", r.stdout)
            self.assertIn("RECORD_START", r.stdout)
            self.assertNotIn("SyntaxError", r.stdout)
            self.assertNotIn("[REVERIFY_VERDICT]", r.stdout)

    def test_a_nul_in_record_start_is_refused_not_a_traceback(self):
        """A NUL cannot be passed to bash at all (`embedded null byte`): without a refusal at the
        lift, --reverify itself dies with a traceback."""
        with tempfile.TemporaryDirectory() as tmp:
            p, shard = self._with_record_start(tmp, b"\x00")
            r = run_trim(p, "--reverify", shard)
            self.assertEqual(r.returncode, 3, r.stdout)
            self.assertIn("[REVERIFY_NOT_LIFTABLE]", r.stdout)
            self.assertNotIn("Traceback", r.stdout)


# =============================================================================================
# The frontier note ("the only missing record is the frontier one ... the shape a bundled finalize
# leaves") and the record-0 diff speak about record 0 ALONE. They are true only when every other
# record is byte-identical and in order across the move -- the condition the stub label already
# requires (`rebuilt == br[1:]`). Without it, an edit to record 0 that also reordered two archived
# records printed the reassuring note and a diff of record 0, and said nothing of the reorder
# (maintainer's point 8 on the pull request).
# =============================================================================================

class TestTheFrontierNoteAndDiffAreForTheFrontierAlone(unittest.TestCase):

    def _repo_with_record_0_edited(self, tmp):
        helper = TestVerifyShNamesAStubFinalize()
        p = make_handoff_repo(tmp)
        shard = helper._trim(p)
        helper._edit_live(p, "commentary about session 0.", "commentary about session 0 (amended).",
                          "record 0, a complete receipt, must change")
        return helper, p, shard

    def _swap_two_archived_records(self, shard):
        text = shard.read_text(encoding="utf-8")
        pos = [text.index("```handoff\nsession: S%d\n" % i) for i in (2, 3, 4)]
        a, b = text[pos[0]:pos[1]], text[pos[1]:pos[2]]
        self.assertNotEqual(a, b)
        shard.write_text(text[:pos[0]] + b + a + text[pos[2]:], encoding="utf-8")

    def test_control_record_0_edited_alone_keeps_the_note_and_the_diff(self):
        with tempfile.TemporaryDirectory() as tmp:
            helper, p, shard = self._repo_with_record_0_edited(tmp)
            helper._commit(p, "trim + record 0 edited")
            v = helper._proof(p, shard)
            self.assertEqual(v.returncode, 1, v.stdout)
            self.assertIn("the only missing record is the frontier one", v.stdout)
            self.assertIn("DIFF: record 0", v.stdout)

    def test_a_reorder_beside_the_edit_withdraws_the_note_and_the_diff_and_names_the_reorder(self):
        with tempfile.TemporaryDirectory() as tmp:
            helper, p, shard = self._repo_with_record_0_edited(tmp)
            self._swap_two_archived_records(shard)
            helper._commit(p, "trim + record 0 edited + two archived records swapped")
            v = helper._proof(p, shard)
            self.assertEqual(v.returncode, 1, v.stdout)
            self.assertNotIn("the shape (BL-27) a bundled finalize leaves", v.stdout,
                             "the reassuring note is not true when other records moved")
            self.assertNotIn("DIFF: record 0", v.stdout, "a diff of record 0 alone would hide the reorder")
            self.assertIn("NOTE: record 0 was edited AND the other record(s) are not byte-identical and in "
                          "order across the move", v.stdout, v.stdout)
            self.assertIn("reordered", v.stdout)

    def test_a_stub_finalize_beside_a_reorder_is_still_not_labelled(self):
        with tempfile.TemporaryDirectory() as tmp:
            helper = TestVerifyShNamesAStubFinalize()
            p = helper._stub_repo(tmp)
            shard = helper._trim(p)
            helper._edit_live(p, "status: pending\n", "status: complete\n", "record 0 must be finalized")
            self._swap_two_archived_records(shard)
            helper._commit(p, "trim + stub finalize + a swap")
            v = helper._proof(p, shard)
            self.assertEqual(v.returncode, 1, v.stdout)
            self.assertNotIn("pending stub", v.stdout)
            self.assertNotIn("DIFF: record 0", v.stdout)


# =============================================================================================
# The stub label ("record 0 was a pending stub ... finalized", exit 4) is earned by (d): nothing
# else failed. `other_fails` is every failure that is not L1 or L3 -- the L2 family, four kinds: a
# front-matter line LOST, a front-matter line LEAKED into the shard, the footer ALTERED, the footer
# MIGRATED into the shard. One test pinned the first. Narrowing `other_fails` to just that kind
# passed all 203 tests (maintainer's point 9 on the pull request), so a stub finalize beside any of
# the other three would have been labelled and exited 4. Each kind gets its own test here.
# =============================================================================================

class TestTheStubLabelNeedsEveryKindOfOtherFailureToBeAbsent(unittest.TestCase):

    # --- a ledger with no footer: HANDOFFS.md ------------------------------------------------

    def _handoffs(self, tmp):
        helper = TestVerifyShNamesAStubFinalize()
        p = helper._stub_repo(tmp)
        shard = helper._trim(p)
        helper._edit_live(p, "status: pending\n", "status: complete\n", "record 0 must be finalized")
        return helper, p, shard

    def test_control_a_stub_finalize_alone_is_labelled(self):
        with tempfile.TemporaryDirectory() as tmp:
            helper, p, shard = self._handoffs(tmp)
            helper._commit(p)
            v = helper._proof(p, shard)
            self.assertEqual(v.returncode, 4, v.stdout)
            self.assertIn("record 0 was a pending stub", v.stdout)

    def test_a_front_matter_line_leaked_into_the_shard_beside_a_finalize_is_not_labelled(self):
        with tempfile.TemporaryDirectory() as tmp:
            helper, p, shard = self._handoffs(tmp)
            text = shard.read_text(encoding="utf-8")
            line = "This file currently holds **0**."          # a long front-matter line of the live ledger
            self.assertNotIn(line + "\n", text.split("```handoff", 1)[0], "control: not already in the shard")
            i = text.index("```handoff")
            shard.write_text(text[:i] + line + "\n\n" + text[i:], encoding="utf-8")   # records untouched
            helper._commit(p)
            v = helper._proof(p, shard)
            self.assertEqual(v.returncode, 1, v.stdout)
            self.assertIn("L2 FRONT MATTER leaked", v.stdout, v.stdout)
            self.assertNotIn("pending stub", v.stdout)
            self.assertNotIn("exit 4", v.stdout)

    # --- a ledger with a footer: CHANGELOG.md, with a stub marker declared for the test ---------

    def _footed(self, tmp):
        """A CHANGELOG fixture with a footer whose record 0 carries a `(in progress)` line, trimmed;
        the frozen proof's STUB_PATTERN is set to match that line (the real CHANGELOG.md declares no
        marker, so this is the only way to put a stub beside a footer), and the stub is finalized in
        the live ledger. Returns (repo, shard path relative to it)."""
        p = make_repo(tmp, footer=True)
        cl = p / "CHANGELOG.md"
        s = cl.read_text(encoding="utf-8")
        old = "entry 0\n\nsee"
        self.assertEqual(s.count(old), 1)
        cl.write_text(s.replace(old, "entry 0\n\n(in progress)\nsee"), encoding="utf-8")
        sh(p, "git", "commit", "-qa", "--amend", "-m", "seed")
        r = run_trim(p, "--file", "CHANGELOG.md", "--write", "--today", "2026-02-01")
        self.assertIn("[WROTE]", r.stdout, r.stdout)
        shard = sorted((p / "docs" / "archive").glob("CHANGELOG-through-*.md"))[0]
        proof = shard.with_name(shard.name + ".verify.sh")
        text = proof.read_text(encoding="utf-8")
        text2 = text.replace("STUB_PATTERN = ''", "STUB_PATTERN = " + repr(r"^\(in progress\)$"))
        self.assertNotEqual(text2, text, "control: the proof must carry an empty STUB_PATTERN")
        proof.write_text(text2, encoding="utf-8")
        live = (p / "CHANGELOG.md")
        t2 = live.read_text(encoding="utf-8")
        self.assertEqual(t2.count("(in progress)\n"), 1, "control: record 0 is retained and still a stub")
        live.write_text(t2.replace("(in progress)\n", "", 1), encoding="utf-8")
        return p, shard

    def _commit_and_prove(self, p, shard):
        sh(p, "git", "add", "-A")
        sh(p, "git", "commit", "-qm", "trim + finalize")
        return sh(p, "bash", shard.relative_to(p).as_posix() + ".verify.sh")

    def test_control_the_footed_fixture_labels_a_stub_finalize_alone(self):
        with tempfile.TemporaryDirectory() as tmp:
            p, shard = self._footed(tmp)
            v = self._commit_and_prove(p, shard)
            self.assertEqual(v.returncode, 4, v.stdout)
            self.assertIn("record 0 was a pending stub", v.stdout)

    def test_an_altered_footer_beside_a_finalize_is_not_labelled(self):
        with tempfile.TemporaryDirectory() as tmp:
            p, shard = self._footed(tmp)
            live = p / "CHANGELOG.md"
            text = live.read_text(encoding="utf-8")
            self.assertEqual(text.count("prepend-only."), 1)
            live.write_text(text.replace("prepend-only.", "prepend-only (edited)."), encoding="utf-8")
            v = self._commit_and_prove(p, shard)
            self.assertEqual(v.returncode, 1, v.stdout)
            self.assertIn("L2 FOOTER is not byte-identical", v.stdout, v.stdout)
            self.assertNotIn("pending stub", v.stdout)

    def test_a_footer_migrated_into_the_shard_beside_a_finalize_is_not_labelled(self):
        with tempfile.TemporaryDirectory() as tmp:
            p, shard = self._footed(tmp)
            text = shard.read_text(encoding="utf-8")
            i = text.index("### ")
            shard.write_text(text[:i] + FOOTER.strip() + "\n\n" + text[i:], encoding="utf-8")   # records untouched
            v = self._commit_and_prove(p, shard)
            self.assertEqual(v.returncode, 1, v.stdout)
            self.assertIn("L2 FOOTER migrated into the shard", v.stdout, v.stdout)
            self.assertNotIn("pending stub", v.stdout)


# =============================================================================================
# The rule had been stated too strongly: "trim while record 0 is complete -- before the claim, or
# after the finalize is committed". A trim committed on its own while record 0 is a pending stub
# passes (record 0 is untouched in that commit), yet the write-time warning advised against it. The
# real rule is the one the proof enforces: do not put the trim in the commit that EDITS record 0
# (maintainer's point 4 on the pull request).
# =============================================================================================

class TestTheTimingRuleIsTheOneTheProofEnforces(unittest.TestCase):

    def test_a_trim_committed_on_its_own_while_record_0_is_a_stub_passes(self):
        """The measurement behind the rewording: the stub is retained, untouched, in the trim commit."""
        with tempfile.TemporaryDirectory() as tmp:
            helper = TestVerifyShNamesAStubFinalize()
            p = helper._stub_repo(tmp)
            shard = helper._trim(p)
            helper._commit(p, "trim, alone: record 0 is still a pending stub")
            v = helper._proof(p, shard)
            self.assertEqual(v.returncode, 0, v.stdout)
            self.assertIn("OK:", v.stdout)

    def test_the_write_time_warning_says_the_trim_is_fine_in_a_commit_of_its_own(self):
        with tempfile.TemporaryDirectory() as tmp:
            helper = TestVerifyShNamesAStubFinalize()
            p = helper._stub_repo(tmp)
            r = run_trim(p, "--file", "HANDOFFS.md", "--cut", "2", "--today", "2026-02-01")
            self.assertIn("FRONTIER_PENDING_STUB", r.stdout, r.stdout)
            self.assertIn(TIMING_RULE, " ".join(r.stdout.split()))
            self.assertIn("goes in a commit of its own", " ".join(r.stdout.split()),
                          "the warning must say what is safe")
            self.assertNotIn("either finalize record 0 and commit that first", r.stdout,
                             "the retired advice: a trim before the finalize is fine")
            self.assertNotIn("or trim before the claim", r.stdout)

    def test_the_constant_does_not_claim_the_trim_must_wait_for_a_complete_record(self):
        self.assertNotIn("before the claim", mod.TRIM_TIMING_RULE)
        self.assertNotIn("after the finalize is committed", mod.TRIM_TIMING_RULE)
        self.assertNotIn("before the claim", mod.VERIFY_TEMPLATE)


# =============================================================================================
# Found while testing the maintainer's point 1, and not one of the nine. The proof finds the trim
# commit with `git log --diff-filter=A -- <shard>`, discarding stderr. If that walk FAILS (a
# treeless partial clone whose remote is gone; a damaged object store) the answer is empty, the
# proof runs in its "trim not yet committed" mode -- HEAD's copy of the live ledger against the
# working tree's, the same file -- and prints OK for a trim that is committed and was never
# compared. Present in 1.5.0. A walk that fails is "the proof did not finish", exit 3.
# =============================================================================================

class TestAFailedHistoryWalkIsNotAnUncommittedTrim(unittest.TestCase):

    def _trimmed(self, tmp, commit):
        p = make_handoff_repo(tmp)
        r = run_trim(p, "--file", "HANDOFFS.md", "--cut", "2", "--write", "--today", "2026-02-01")
        self.assertIn("[WROTE]", r.stdout, r.stdout)
        shard = sorted((p / "docs" / "archive").glob("HANDOFFS-through-*.md"))[0].relative_to(p).as_posix()
        if commit:
            sh(p, "git", "add", "-A")
            sh(p, "git", "commit", "-qm", "trim")
        return p, shard

    def test_control_a_committed_trim_is_proved_against_its_commit(self):
        with tempfile.TemporaryDirectory() as tmp:
            p, shard = self._trimmed(tmp, commit=True)
            v = sh(p, "bash", shard + ".verify.sh")
            self.assertEqual(v.returncode, 0, v.stdout)
            self.assertIn("the trim commit", v.stdout)
            self.assertNotIn("not yet committed", v.stdout)

    def test_control_an_uncommitted_trim_is_still_proved_against_head(self):
        with tempfile.TemporaryDirectory() as tmp:
            p, shard = self._trimmed(tmp, commit=False)
            v = sh(p, "bash", shard + ".verify.sh")
            self.assertEqual(v.returncode, 0, v.stdout)
            self.assertIn("not yet committed", v.stdout)

    def test_a_history_walk_that_fails_is_the_abort_not_a_pass(self):
        with tempfile.TemporaryDirectory() as tmp:
            p, shard = self._trimmed(tmp, commit=True)
            sha = sh(p, "git", "rev-parse", "HEAD^^{tree}").stdout.strip()
            obj = p / ".git" / "objects" / sha[:2] / sha[2:]
            self.assertTrue(obj.is_file(), "control: the parent's root tree must be a loose object")
            obj.chmod(0o644)
            obj.unlink()
            self.assertNotEqual(sh(p, "git", "log", "--diff-filter=A", "-1", "--format=%H", "--", shard).returncode,
                                0, "control: the walk must fail here")
            v = sh(p, "bash", shard + ".verify.sh")
            self.assertEqual(v.returncode, 3, v.stdout)
            self.assertIn("did not finish", v.stdout)
            self.assertNotIn("OK:", v.stdout, "a proof that compared nothing must not say OK")
            self.assertNotIn("not yet committed", v.stdout, "and must not pretend the trim is uncommitted")


# =============================================================================================
# Upstream issue #97: the proof found the trim commit with `git log --diff-filter=A -1`, the NEWEST
# commit that added the shard. Delete a shard and restore it and the newest add is the restore
# commit; judged that way the ledger did not change, nothing was "archived", the shard's records all
# counted as "added", and a trim that had lost a record printed OK.
#
# The oldest add is not the answer either: the trimmer reuses a shard name once the working tree no
# longer holds it, so after a trim is reverted and written again the oldest add is the REVERTED
# trim. What identifies the trim is what a change did: it took records out of the ledger and put
# them in this shard. The proof judges the newest such change, the uncommitted one first, and when
# there is none it says so as a FAIL; it never prints OK for a state in which nothing moved.
# =============================================================================================

class TestTheProofJudgesTheTrimNotTheNewestAdd(unittest.TestCase):

    DROPPED = r"(?s)```handoff\nsession: S3\n.*?(?=```handoff\n)"

    def _commit(self, p, message):
        sh(p, "git", "add", "-A")
        r = sh(p, "git", "commit", "-qm", message)
        self.assertEqual(r.returncode, 0, r.stdout)
        return sh(p, "git", "rev-parse", "HEAD").stdout.strip()

    def _trim(self, p, *extra):
        r = run_trim(p, "--file", "HANDOFFS.md", "--write", "--today", "2026-02-01", *(extra or ("--cut", "2")))
        self.assertIn("[WROTE]", r.stdout, r.stdout)
        found = sh(p, "git", "ls-files", "--others", "--exclude-standard", "docs/archive").stdout.split()
        return [f for f in found if f.endswith(".md")][0]

    def _drop(self, p, rel, pattern=DROPPED):
        """Lose one archived record from the shard."""
        f = p / rel
        text = f.read_text(encoding="utf-8")
        lossy = re.sub(pattern, "", text, count=1)
        self.assertNotEqual(lossy, text, "fixture: nothing was dropped")
        f.write_text(lossy, encoding="utf-8")

    def _delete_and_restore(self, p, rel, with_ledger_entry=False):
        def entry(what):
            if with_ledger_entry:      # the shape the ledger co-staging hook forces on every commit
                f = p / "CHANGELOG.md"
                f.write_text(f.read_text(encoding="utf-8").replace(
                    "### ", "### 2026-02-02 · [ad hoc] %s\n\nbody\n\n### " % what, 1), encoding="utf-8")
        held = (p / rel).read_bytes()
        sh(p, "git", "rm", "-q", rel)
        entry("delete the shard")
        self._commit(p, "delete the shard")
        (p / rel).write_bytes(held)
        entry("restore the shard")
        return self._commit(p, "restore the shard")

    def _proof(self, p, rel, script=None):
        if script is None:
            return sh(p, "bash", rel + ".verify.sh")
        return sh(p, "bash", "-c", script)

    def _assert_the_loss_is_reported(self, v, trim_sha):
        self.assertEqual(v.returncode, 1, v.stdout)
        self.assertIn("source : the trim commit %s" % trim_sha[:7], v.stdout)
        self.assertIn("MISSING: session: S3", v.stdout)
        self.assertNotIn("OK:", v.stdout)

    def test_control_the_lossy_trim_is_red_as_committed(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = make_handoff_repo(tmp)
            rel = self._trim(p)
            self._drop(p, rel)
            trim = self._commit(p, "trim, losing a record")
            self._assert_the_loss_is_reported(self._proof(p, rel), trim)

    def test_a_lossy_trim_stays_red_after_the_shard_is_deleted_and_restored(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = make_handoff_repo(tmp)
            rel = self._trim(p)
            self._drop(p, rel)
            trim = self._commit(p, "trim, losing a record")
            restore = self._delete_and_restore(p, rel)
            self.assertEqual(sh(p, "git", "log", "--diff-filter=A", "-1", "--format=%H", "--", rel).stdout.strip(),
                             restore, "control: the newest add really is the restore commit")
            v = self._proof(p, rel)
            self._assert_the_loss_is_reported(v, trim)
            self.assertIn("passed over 1 newer commit(s)", v.stdout)

    def test_reverify_reports_it_too(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = make_handoff_repo(tmp)
            rel = self._trim(p)
            self._drop(p, rel)
            self._commit(p, "trim, losing a record")
            self._delete_and_restore(p, rel)
            r = run_trim(p, "--reverify", rel)
            self.assertIn("[REVERIFY_VERDICT] exit 1", r.stdout, r.stdout)
            self.assertIn("MISSING: session: S3", r.stdout)

    def test_a_lossless_trim_is_proved_against_its_own_commit_after_a_restore(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = make_handoff_repo(tmp)
            rel = self._trim(p)
            trim = self._commit(p, "trim")
            self._delete_and_restore(p, rel)
            v = self._proof(p, rel)
            self.assertEqual(v.returncode, 0, v.stdout)
            self.assertIn("source : the trim commit %s" % trim[:7], v.stdout)
            self.assertIn("6 before = 2 retained + 4 archived", v.stdout)

    def test_a_restore_that_also_writes_a_ledger_entry_is_still_passed_over(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = make_repo(tmp)
            r = run_trim(p, "--file", "CHANGELOG.md", "--write", "--today", "2026-02-01")
            self.assertIn("[WROTE]", r.stdout, r.stdout)
            rel = sorted((p / "docs" / "archive").glob("CHANGELOG-through-*.md"))[0].relative_to(p).as_posix()
            self._drop(p, rel, r"(?s)### \S+ · \[ad hoc\] entry 20\n.*?(?=### )")
            trim = self._commit(p, "trim, losing an entry")
            self._delete_and_restore(p, rel, with_ledger_entry=True)
            v = self._proof(p, rel)
            self.assertEqual(v.returncode, 1, v.stdout)
            self.assertIn("source : the trim commit %s" % trim[:7], v.stdout)
            self.assertIn("entry 20", v.stdout.split("MISSING:", 1)[-1].splitlines()[0])

    def _reverted_then_trimmed_again(self, p, lossy, commit):
        first = self._trim(p)
        self._commit(p, "trim 1")
        r = sh(p, "git", "revert", "--no-edit", "HEAD")
        self.assertEqual(r.returncode, 0, r.stdout)
        rel = self._trim(p)
        self.assertEqual(rel, first, "control: the second trim reuses the first one's shard name")
        if lossy:
            self._drop(p, rel)
        return rel, (self._commit(p, "trim 2") if commit else None)

    def test_after_a_revert_the_second_trim_is_the_one_judged(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = make_handoff_repo(tmp)
            rel, second = self._reverted_then_trimmed_again(p, lossy=True, commit=True)
            self._assert_the_loss_is_reported(self._proof(p, rel), second)
            # NARROWED: walking to the OLDEST add, the issue's first suggestion, judges the reverted
            # trim and passes the loss.
            script = (p / (rel + ".verify.sh")).read_text(encoding="utf-8")
            narrowed = script.replace('-- "$SHARD" 2>/dev/null)"', '-- "$SHARD" 2>/dev/null | tail -1)"')
            self.assertNotEqual(narrowed, script, "fixture: the walk line was not found")
            v = self._proof(p, rel, narrowed)
            self.assertEqual(v.returncode, 0, v.stdout)

    def test_after_a_revert_an_uncommitted_second_trim_is_the_one_judged(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = make_handoff_repo(tmp)
            rel, _ = self._reverted_then_trimmed_again(p, lossy=True, commit=False)
            v = self._proof(p, rel)
            self.assertEqual(v.returncode, 1, v.stdout)
            self.assertIn("not yet committed", v.stdout)
            self.assertIn("MISSING: session: S3", v.stdout)

    def test_control_a_lossless_uncommitted_second_trim_passes_against_head(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = make_handoff_repo(tmp)
            rel, _ = self._reverted_then_trimmed_again(p, lossy=False, commit=False)
            v = self._proof(p, rel)
            self.assertEqual(v.returncode, 0, v.stdout)
            self.assertIn("not yet committed", v.stdout)

    def test_a_later_uncommitted_trim_does_not_displace_an_earlier_shards_commit(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = make_handoff_repo(tmp)
            first = self._trim(p, "--cut", "4")
            trim = self._commit(p, "trim 1")
            second = self._trim(p, "--cut", "2", "--force")
            self.assertNotEqual(first, second, "control: two different shards")
            v = self._proof(p, first)
            self.assertEqual(v.returncode, 0, v.stdout)
            self.assertIn("source : the trim commit %s" % trim[:7], v.stdout)

    def _assert_no_trim_found(self, v):
        self.assertEqual(v.returncode, 1, v.stdout)
        self.assertIn("FAIL: no record left HANDOFFS.md for", v.stdout)
        self.assertNotIn("OK:", v.stdout)
        self.assertNotIn("source : the trim commit", v.stdout)

    def test_a_shard_first_added_by_a_merge_commit_is_not_proved_against_itself(self):
        """The walk reads no merge diffs, so it finds no add; the proof then compared HEAD with a
        working tree equal to it, and said OK."""
        with tempfile.TemporaryDirectory() as tmp:
            p = make_handoff_repo(tmp)
            rel = self._trim(p)
            self._drop(p, rel)
            sh(p, "git", "add", "-A")
            tree = sh(p, "git", "write-tree").stdout.strip()
            side = sh(p, "git", "commit-tree", "HEAD^{tree}", "-p", "HEAD", "-m", "side").stdout.strip()
            merge = sh(p, "git", "commit-tree", tree, "-p", "HEAD", "-p", side, "-m", "merge that trims").stdout.strip()
            self.assertEqual(sh(p, "git", "reset", "-q", "--soft", merge).returncode, 0)
            self.assertEqual(sh(p, "git", "status", "--porcelain").stdout, "", "control: all committed")
            self.assertEqual(sh(p, "git", "log", "--diff-filter=A", "--format=%H", "--", rel).stdout, "",
                             "control: the walk sees no commit that added the shard")
            self._assert_no_trim_found(self._proof(p, rel))

    def test_a_shard_committed_after_the_records_left_the_ledger_is_not_proved(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = make_handoff_repo(tmp)
            rel = self._trim(p)
            self._drop(p, rel)
            sh(p, "git", "add", "HANDOFFS.md", "CHANGELOG.md")
            self.assertEqual(sh(p, "git", "commit", "-qm", "the ledger half").returncode, 0)
            self._commit(p, "the shard, later")
            self._assert_no_trim_found(self._proof(p, rel))

    def test_in_a_shallow_clone_a_restore_alone_is_not_a_verdict(self):
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as other:
            p = make_handoff_repo(tmp)
            rel = self._trim(p)
            self._commit(p, "trim")
            self._delete_and_restore(p, rel)
            clone = Path(other) / "clone"
            r = sh(other, "git", "clone", "-q", "--depth", "2", p.resolve().as_uri(), str(clone))
            self.assertEqual(r.returncode, 0, r.stdout)
            self.assertEqual(sh(clone, "git", "rev-list", "--count", "HEAD").stdout.strip(), "2",
                             "control: the trim commit is not in the clone")
            v = self._proof(clone, rel)
            self.assertEqual(v.returncode, 3, v.stdout)
            self.assertIn("did not finish", v.stdout)
            self.assertNotIn("OK:", v.stdout)

    def test_the_log_follow_setting_does_not_move_the_walk(self):
        """Under log.follow=true git reads a new shard as a COPY of the ledger, so the add filter
        answered with the commit that added the ledger and a lossless trim could not be proved."""
        with tempfile.TemporaryDirectory() as tmp:
            p = make_handoff_repo(tmp)
            empty = sh(p, "git", "hash-object", "-t", "tree", "-w", "--stdin").stdout.strip()
            root = sh(p, "git", "commit-tree", empty, "-m", "root").stdout.strip()
            seed = sh(p, "git", "commit-tree", "HEAD^{tree}", "-p", root, "-m", "seed").stdout.strip()
            self.assertEqual(sh(p, "git", "reset", "-q", "--soft", seed).returncode, 0)
            rel = self._trim(p)
            trim = self._commit(p, "trim")
            sh(p, "git", "config", "log.follow", "true")
            self.assertTrue(sh(p, "git", "log", "-1", "--name-status", "--format=", "--", rel).stdout.strip()
                            .startswith("C"), "control: under the setting git calls the shard a copy")
            v = self._proof(p, rel)
            self.assertEqual(v.returncode, 0, v.stdout)
            self.assertIn("source : the trim commit %s" % trim[:7], v.stdout)

    def test_crlf_checkout_of_a_committed_trim_is_still_proved_against_its_commit(self):
        """The working tree is asked first, so it must not be mistaken for an uncommitted trim when
        only its line endings differ from HEAD's."""
        with tempfile.TemporaryDirectory() as tmp:
            p = make_handoff_repo(tmp)
            rel = self._trim(p)
            trim = self._commit(p, "trim")
            sh(p, "git", "config", "core.autocrlf", "true")
            for name in ("HANDOFFS.md", rel):
                (p / name).unlink()
            sh(p, "git", "checkout", "-q", "--", "HANDOFFS.md", rel)
            for name in ("HANDOFFS.md", rel):
                self.assertIn(b"\r\n", (p / name).read_bytes(), "control: the checkout is CRLF")
            r = run_trim(p, "--reverify", rel)
            self.assertIn("[REVERIFY_VERDICT] exit 0", r.stdout, r.stdout)
            self.assertIn("source : the trim commit %s" % trim[:7], r.stdout)


# =============================================================================================
# Issue #93, the third order -- an uncommitted edit to a ledger's FRONT MATTER. The proof's L2
# requires every non-blank line of the parent's front matter to survive verbatim in the trim
# commit (a declared regenerated field's own value excepted), while the writer's own L2 compares
# the working tree before and after THIS run. An edit above the first record that is uncommitted
# when the trimmer runs is invisible to the writer and fatal to the proof if it lands in the trim
# commit: [L2_OK] at write time, "L2 FRONT MATTER lost" afterwards. The maintainer saw it with an
# `ACTIVE TASK` edit in a notes file's front matter, but the proof's rule is general, so the
# guard is too.
#
# ADVISORY like its two siblings (exit 0, the write proceeds). It mirrors the proof's test, no
# more: it fires when a non-blank line HEAD's front matter holds is absent from the working
# tree's, and is silent when the edit only ADDS lines, when only blank lines differ, when only a
# declared regenerated field's value moved, when the lines merely changed places, when a checkout
# converted the line endings, and when HEAD holds no version to compare.
# =============================================================================================

FRONT_MATTER_CODE = "FRONTIER_FRONT_MATTER_UNCOMMITTED"
FRONT_MATTER_RULE = "a commit of its own, never in the same commit that edits the front matter"


class TestWriteTimeGuardForAFrontMatterEdit(unittest.TestCase):

    TITLE = "# Handoff Receipts\n"

    def _edit(self, p, name, old, new):
        f = p / name
        t = f.read_text(encoding="utf-8")
        t2 = t.replace(old, new, 1)
        self.assertNotEqual(t2, t, "control: %r must be present and change" % old)
        f.write_text(t2, encoding="utf-8")

    def _uncommitted(self, p, name):
        self.assertEqual(sh(p, "git", "status", "--porcelain", name).stdout.split()[0], "M",
                         "control: the edit must be uncommitted")

    def _document_commit(self, p):
        """A commit that touches a ledger must record itself in CHANGELOG.md, or the trimmer's own P1
        check refuses to run and the guard is never reached (as in the stub-finalize guard's tests)."""
        cl = p / "CHANGELOG.md"
        t = cl.read_text(encoding="utf-8")
        at = t.index("### ")
        cl.write_text(t[:at] + "### 2026-01-31 · [ad hoc] a documented commit\n\nbody\n\n" + t[at:],
                      encoding="utf-8")

    def _proof(self, p):
        shard = sorted((p / "docs" / "archive").glob("HANDOFFS-through-*.md"))[0]
        return sh(p, "bash", str(shard) + ".verify.sh")

    # --- it fires, and says what is true -----------------------------------------------------

    def test_an_uncommitted_front_matter_edit_fires_and_names_the_way_out(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = make_handoff_repo(tmp)
            self._edit(p, "HANDOFFS.md", self.TITLE, "# Handoff Receipts (hand edited)\n")
            self._uncommitted(p, "HANDOFFS.md")
            r = ev(p, "HANDOFFS.md", cut="2")
            self.assertIn(FRONT_MATTER_CODE, r.codes, r.codes)
            self.assertEqual(r.exit, 0, "advisory: nothing is refused")
            msg = next(f.message for f in r.findings if f.code == FRONT_MATTER_CODE)
            flat = " ".join(msg.split())
            self.assertIn("1 line(s)", flat, "the count of lines HEAD holds and the tree lost")
            self.assertIn("'# Handoff Receipts'", flat, "the first lost line is quoted")
            self.assertIn("Commit the front-matter edit first", flat, "the way out")
            self.assertIn(FRONT_MATTER_RULE, flat, "the one rule, in words")
            self.assertIn("Advisory: nothing is refused", flat)

    def test_the_cli_prints_the_finding_and_still_completes_the_dry_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = make_handoff_repo(tmp)
            self._edit(p, "HANDOFFS.md", self.TITLE, "# Handoff Receipts (hand edited)\n")
            r = run_trim(p, "--file", "HANDOFFS.md", "--cut", "2", "--today", "2026-02-01")
            self.assertIn("[%s]" % FRONT_MATTER_CODE, r.stdout, r.stdout)
            self.assertIn("[DRY_RUN]", r.stdout)
            self.assertEqual(r.returncode, 0, r.stdout)

    def test_the_guard_does_not_refuse_the_write(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = make_handoff_repo(tmp)
            self._edit(p, "HANDOFFS.md", self.TITLE, "# Handoff Receipts (hand edited)\n")
            r = run_trim(p, "--file", "HANDOFFS.md", "--cut", "2", "--write", "--today", "2026-02-01")
            self.assertIn("[%s]" % FRONT_MATTER_CODE, r.stdout, r.stdout)
            self.assertIn("[WROTE]", r.stdout, "advisory, never a refusal: " + r.stdout)
            self.assertEqual(r.returncode, 0, r.stdout)

    def test_the_consequence_it_names_is_real(self):
        """The message says the writer reports L2_OK and the proof ends red. Both halves, measured:
        the write passes its own L2, and the committed trim's proof reads the edited line as lost."""
        with tempfile.TemporaryDirectory() as tmp:
            p = make_handoff_repo(tmp)
            self._edit(p, "HANDOFFS.md", self.TITLE, "# Handoff Receipts (hand edited)\n")
            r = ev(p, "HANDOFFS.md", cut="2", write=True)
            self.assertIn(FRONT_MATTER_CODE, r.codes, r.codes)
            self.assertIn("L2_OK", r.codes, "the writer's L2 compares the tree before and after this run")
            self.assertIn("WROTE", r.codes, r.codes)
            sh(p, "git", "add", "-A")
            sh(p, "git", "commit", "-qm", "front-matter edit and trim, bundled")
            v = self._proof(p)
            self.assertEqual(v.returncode, 1, v.stdout)
            self.assertIn("L2 FRONT MATTER lost 1 line(s)", v.stdout, v.stdout)

    def test_the_advised_order_gives_a_passing_proof(self):
        """The message's way out must WORK: commit the edit, then trim in a commit of its own."""
        with tempfile.TemporaryDirectory() as tmp:
            p = make_handoff_repo(tmp)
            self._edit(p, "HANDOFFS.md", self.TITLE, "# Handoff Receipts (hand edited)\n")
            self._document_commit(p)
            sh(p, "git", "commit", "-qam", "edit the front matter")
            r = ev(p, "HANDOFFS.md", cut="2", write=True)
            self.assertNotIn(FRONT_MATTER_CODE, r.codes, r.codes)
            self.assertIn("WROTE", r.codes, r.codes)
            sh(p, "git", "add", "-A")
            sh(p, "git", "commit", "-qm", "trim")
            v = self._proof(p)
            self.assertEqual(v.returncode, 0, v.stdout)
            self.assertIn("OK: L1, L2/front-matter, L3 hold", v.stdout, v.stdout)

    # --- the ledgers it covers ----------------------------------------------------------------

    def test_it_fires_for_the_changelog_too(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = make_handoff_repo(tmp)
            self._edit(p, "CHANGELOG.md", "Front matter.\n", "Front matter, hand edited.\n")
            r = ev(p, "CHANGELOG.md", cut="2")
            self.assertIn(FRONT_MATTER_CODE, r.codes, r.codes)

    def test_it_counts_every_lost_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = make_handoff_repo(tmp)
            self._edit(p, "CHANGELOG.md", "Front matter.\n", "Front matter, hand edited.\n")
            self._edit(p, "CHANGELOG.md", "# Changelog\n", "# Changelog (hand edited)\n")
            r = ev(p, "CHANGELOG.md", cut="2")
            msg = next(f.message for f in r.findings if f.code == FRONT_MATTER_CODE)
            self.assertIn("2 line(s)", msg)
            self.assertIn("'# Changelog'", msg, "the first lost line in HEAD's order is the one quoted")
            self.assertNotIn("Front matter.", msg)

    # --- the silences: the proof's own test, no stronger ------------------------------------

    def test_a_clean_tree_is_silent(self):
        with tempfile.TemporaryDirectory() as tmp:
            r = ev(make_handoff_repo(tmp), "HANDOFFS.md", cut="2")
            self.assertNotIn(FRONT_MATTER_CODE, r.codes, r.codes)

    def test_an_edit_that_only_adds_lines_is_silent(self):
        """The proof lets front matter GAIN lines (the shard pointer, a new heading); only a lost
        line ends red."""
        with tempfile.TemporaryDirectory() as tmp:
            p = make_handoff_repo(tmp)
            self._edit(p, "HANDOFFS.md", self.TITLE, self.TITLE + "\nA note added by hand.\n")
            self._uncommitted(p, "HANDOFFS.md")
            r = ev(p, "HANDOFFS.md", cut="2")
            self.assertNotIn(FRONT_MATTER_CODE, r.codes, r.codes)

    def test_a_blank_line_difference_is_silent(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = make_handoff_repo(tmp)
            self._edit(p, "HANDOFFS.md", self.TITLE + "\n", self.TITLE + "\n\n\n")
            self._uncommitted(p, "HANDOFFS.md")
            r = ev(p, "HANDOFFS.md", cut="2")
            self.assertNotIn(FRONT_MATTER_CODE, r.codes, r.codes)

    def test_a_front_matter_with_every_blank_line_removed_is_silent(self):
        """The proof skips blank lines (`if ln.strip()`), so HEAD's blank lines are never 'lost',
        even when the working tree holds none at all to match them against."""
        with tempfile.TemporaryDirectory() as tmp:
            p = make_handoff_repo(tmp)
            f = p / "HANDOFFS.md"
            front, rest = f.read_text(encoding="utf-8").split("---\n\n", 1)
            self.assertIn("\n\n", front, "control: HEAD's front matter holds blank lines")
            f.write_text(front.replace("\n\n", "\n") + "---\n" + rest, encoding="utf-8")
            self._uncommitted(p, "HANDOFFS.md")
            r = ev(p, "HANDOFFS.md", cut="2")
            self.assertNotIn(FRONT_MATTER_CODE, r.codes, r.codes)

    def test_a_change_to_a_declared_regenerated_value_alone_is_silent(self):
        """`This file currently holds **N**` is rewritten by every trim; the proof excuses it, so a
        warning about it would be noise on every run that touched the count."""
        with tempfile.TemporaryDirectory() as tmp:
            p = make_handoff_repo(tmp)
            self._edit(p, "HANDOFFS.md", "holds **0**", "holds **9**")
            self._uncommitted(p, "HANDOFFS.md")
            r = ev(p, "HANDOFFS.md", cut="2")
            self.assertNotIn(FRONT_MATTER_CODE, r.codes, r.codes)

    def test_a_regenerated_value_edit_beside_a_real_edit_still_fires_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = make_handoff_repo(tmp)
            self._edit(p, "HANDOFFS.md", "holds **0**", "holds **9**")
            self._edit(p, "HANDOFFS.md", self.TITLE, "# Handoff Receipts (hand edited)\n")
            r = ev(p, "HANDOFFS.md", cut="2")
            msg = next(f.message for f in r.findings if f.code == FRONT_MATTER_CODE)
            self.assertIn("1 line(s)", msg, "only the title is lost; the count line has its partner")

    def test_a_regenerated_field_line_with_other_text_changed_still_fires(self):
        """The carve-out is the field's own value, not the whole line: a reword just outside the
        field is a real edit, as in the proof (BL-27)."""
        with tempfile.TemporaryDirectory() as tmp:
            p = make_handoff_repo(tmp)
            self._edit(p, "HANDOFFS.md", "holds **0**.", "holds **9**!")
            self._uncommitted(p, "HANDOFFS.md")
            r = ev(p, "HANDOFFS.md", cut="2")
            self.assertIn(FRONT_MATTER_CODE, r.codes, r.codes)

    def test_lines_that_only_changed_places_are_silent(self):
        """The proof tests membership in the set of whole lines, not order."""
        with tempfile.TemporaryDirectory() as tmp:
            p = make_handoff_repo(tmp)
            self._edit(p, "CHANGELOG.md", "Front matter.\nRetained entries: **0**.\n",
                       "Retained entries: **0**.\nFront matter.\n")
            self._uncommitted(p, "CHANGELOG.md")
            r = ev(p, "CHANGELOG.md", cut="2")
            self.assertNotIn(FRONT_MATTER_CODE, r.codes, r.codes)

    def test_converted_line_endings_are_not_an_edit(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = make_handoff_repo(tmp)
            f = p / "HANDOFFS.md"
            f.write_bytes(f.read_bytes().replace(b"\n", b"\r\n"))
            self._uncommitted(p, "HANDOFFS.md")
            r = ev(p, "HANDOFFS.md", cut="2")
            self.assertNotIn(FRONT_MATTER_CODE, r.codes, r.codes)

    def test_a_head_the_grammar_cannot_classify_is_silent_not_a_crash(self):
        """HEAD's copy declares footer_mode 'none' yet ends in a standalone '---' with prose after
        it, which classify_zones refuses (ZONE_UNCLASSIFIED). The guard compares nothing then; it
        must not raise, and it must not call the front matter lost."""
        with tempfile.TemporaryDirectory() as tmp:
            p = make_handoff_repo(tmp)
            f = p / "HANDOFFS.md"
            clean = f.read_text(encoding="utf-8")
            f.write_text(clean + "\n---\n\nTrailing prose the config cannot name.\n", encoding="utf-8")
            self._document_commit(p)
            sh(p, "git", "commit", "-qam", "trailing prose after the last receipt")
            f.write_text(clean.replace(self.TITLE, "# Handoff Receipts (hand edited)\n", 1), encoding="utf-8")
            self._uncommitted(p, "HANDOFFS.md")
            r = ev(p, "HANDOFFS.md", cut="2")
            self.assertNotIn(FRONT_MATTER_CODE, r.codes, r.codes)

    def test_a_ledger_with_no_committed_version_is_silent(self):
        """Nothing in HEAD to compare, so nothing can be lost."""
        with tempfile.TemporaryDirectory() as tmp:
            p = make_handoff_repo(tmp)
            sh(p, "git", "rm", "-q", "--cached", "HANDOFFS.md")
            self._document_commit(p)
            sh(p, "git", "commit", "-qam", "untrack the receipts")
            self.assertEqual(sh(p, "git", "cat-file", "-e", "HEAD:HANDOFFS.md").returncode != 0, True,
                             "control: HEAD must hold no HANDOFFS.md")
            r = ev(p, "HANDOFFS.md", cut="2")
            self.assertNotIn(FRONT_MATTER_CODE, r.codes, r.codes)


# =============================================================================================
# A ledger under methodology/.
#
# The trimmer derives where a shard goes, and how a link is rebased, from the DIRECTORY the trimmed
# ledger sits in. Legacy (a root ledger): shards in docs/archive/, links climb two levels. New (a
# ledger under methodology/): shards in methodology/archive/, links climb one, and a
# link that already starts with ../ is now ordinary, because the ledger is one level down and a
# project file is exactly such a link. The legacy output must stay byte-for-byte what it was.
# =============================================================================================

import posixpath

LEGACY_RECORDS = ["### 2026-01-01 · [ad hoc] one\n\nsee [a](a.md), [b](docs/b.md), [u](https://x.org/y), "
                  "[f](#f) and `[c](c.md)`\n\n"]
LEGACY_SHARD = "docs/archive/CHANGELOG-through-2026-01-01.md"
LEGACY_SPAN = ("2026-01-01", "2026-01-01")
GOLD_SHARD = '# CHANGELOG.md — archive: 2026-01-01 → 2026-01-01\n\nRetired records from [`CHANGELOG.md`](../../CHANGELOG.md), moved here so the live ledger stays small enough to read\nin one pass. Same format, same newest-on-top order — this is the same ledger, continued.\n\nHolds **1 record(s), 2026-01-01 → 2026-01-01**. Cut key: `2026-01-01`. Counts here are computed from the file\nitself, never carried forward. This shard is frozen: it states no forward-looking rule,\nbecause the live file owns those and a copy of one was wrong a day after it was written.\n\n---\n\n### 2026-01-01 · [ad hoc] one\n\nsee [a](../../a.md), [b](../../docs/b.md), [u](https://x.org/y), [f](#f) and `[c](c.md)`\n\n'
GOLD_POINTER = '**Archived 1 record(s), 2026-01-01 → 2026-01-01** into [`docs/archive/CHANGELOG-through-2026-01-01.md`](docs/archive/CHANGELOG-through-2026-01-01.md) — same format, same order, frozen.\nLosslessness is proved by [`docs/archive/CHANGELOG-through-2026-01-01.md.verify.sh`](docs/archive/CHANGELOG-through-2026-01-01.md.verify.sh), which re-derives L1/L2/L3 from git; run it rather\nthan trusting this sentence. Written by `methodology_trim.py` v@VER@.\n\n'
GOLD_ENTRY = "### 2026-02-01 · [ad hoc] Ledger trim: `CHANGELOG.md` → `docs/archive/CHANGELOG-through-2026-01-01.md` (1 record(s), 1,000 B → 500 B)\n\n**Written by:** `methodology_trim.py` v@VER@ — a tool action, not a session's judgment.\nMoved the oldest **1** record(s) (2026-01-01 → 2026-01-01) out of [`CHANGELOG.md`](CHANGELOG.md) into\n[`docs/archive/CHANGELOG-through-2026-01-01.md`](docs/archive/CHANGELOG-through-2026-01-01.md). Losslessness is asserted by L1 (records-zone concatenation), L2 (zone\npinning) and L3 (record partition), and is **re-derivable** — run [`docs/archive/CHANGELOG-through-2026-01-01.md.verify.sh`](docs/archive/CHANGELOG-through-2026-01-01.md.verify.sh)\nrather than trusting a digest printed here. Live file 1,000 B → 500 B (−50.0%).\n\n"
GOLD_REBASED = '### 2026-01-01 · [ad hoc] one\n\nsee [a](../../a.md), [b](../../docs/b.md), [u](https://x.org/y), [f](#f) and `[c](c.md)`\n\n'
FIXTURE_PROOF_TEMPLATE = REPO / "tools" / "fixtures" / "trim-verify-template-1.9.1.sh"


def to_new_layout(p, runner=True, product=False):
    """Move a make_repo() / make_handoff_repo() tree under methodology/ the way the migration will: the
    ledgers in one commit that touches the new ledger path, so the ledger frontier is that commit and
    the undocumented set is empty. The runner file is what makes the resolver read the tree as `new`.
    `product` adds the project's own changelog at the root in that same commit."""
    (p / "methodology" / "archive").mkdir(parents=True, exist_ok=True)
    for name in ("CHANGELOG.md", "HANDOFFS.md"):
        if (p / name).exists():
            sh(p, "git", "mv", name, "methodology/" + name)
    for d in (p / "docs" / "archive", p / "docs"):    # make_repo() pre-creates the legacy directory; a real tree has none
        if d.is_dir() and not any(d.iterdir()):
            d.rmdir()
    if runner:
        (p / "methodology" / "SESSION_RUNNER.md").write_text("the runner\n", encoding="utf-8")
    if product:
        (p / "CHANGELOG.md").write_text("# Product changelog\n\n## 1.0\n\n- shipped, see [docs](docs/x.md)\n",
                                        encoding="utf-8")
    sh(p, "git", "add", "-A")
    sh(p, "git", "commit", "-qm", "move the ledgers under methodology/")
    return p


def with_parent_link(p, rel="methodology/CHANGELOG.md"):
    """Add one entry-level link that climbs out of methodology/ -- the convention for a new
    ledger's link to a project file -- to EVERY record, in a commit of its own."""
    f = p / rel
    f.write_text(f.read_text(encoding="utf-8").replace("[abs](https://example.com/a)",
                                                       "[up](../docs/x.md), [abs](https://example.com/a)"),
                 encoding="utf-8")
    sh(p, "git", "add", "-A")
    sh(p, "git", "commit", "-qm", "links to a project file")
    return p


def new_repo(tmp, **kw):
    p = make_repo(tmp, **{k: v for k, v in kw.items() if k in ("n_records", "body", "footer")})
    to_new_layout(p, runner=kw.get("runner", True), product=kw.get("product", False))
    if kw.get("parent_link", True):
        with_parent_link(p)
    return p


def trim_new(p, *extra, rel="methodology/CHANGELOG.md"):
    return run_trim(p, "--file", rel, "--today", "2026-02-01", *extra)


def written_shard(p, stem="CHANGELOG", where="methodology/archive"):
    found = sorted((p / where).glob(stem + "-through-*.md"))
    return found[-1] if found else None


class TestTheLayoutIsDerivedFromTheLedgersDirectory(unittest.TestCase):

    def test_a_root_ledger_is_legacy_and_one_under_methodology_is_new(self):
        for rel in ("CHANGELOG.md", "HANDOFFS.md", "starter-kit/CHANGELOG.md", "docs/methodology/CHANGELOG.md"):
            self.assertEqual(mod.layout_for(rel), mod.LEGACY, rel)
        for rel in ("methodology/CHANGELOG.md", "methodology/HANDOFFS.md"):
            self.assertEqual(mod.layout_for(rel), mod.NEW, rel)

    def test_the_two_layouts_say_what_the_plan_says(self):
        self.assertEqual((mod.LEGACY.archive_dir, mod.LEGACY.rebase_prefix, mod.LEGACY.parent_links),
                         ("docs/archive", "../../", False))
        self.assertEqual((mod.NEW.archive_dir, mod.NEW.rebase_prefix, mod.NEW.parent_links),
                         ("methodology/archive", "../", True))

    def test_the_prefix_is_the_climb_from_the_archive_to_the_ledgers_directory(self):
        for lay, ledger_dir in ((mod.LEGACY, ""), (mod.NEW, "methodology")):
            self.assertEqual(lay.rebase_prefix, posixpath.relpath(ledger_dir or ".", lay.archive_dir) + "/")

    def test_the_old_constants_still_name_the_legacy_halves(self):
        self.assertEqual((mod.ARCHIVE_DIR, mod.REBASE_PREFIX), (mod.LEGACY.archive_dir, mod.LEGACY.rebase_prefix))

    def test_a_ledger_is_what_the_resolver_finds_not_a_fixed_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            self.assertEqual(mod.ledger_rel_for(p), "CHANGELOG.md", "no ledger yet: the legacy default, as before")
            (p / "CHANGELOG.md").write_text("x\n")
            self.assertEqual(mod.ledger_rel_for(p), "CHANGELOG.md")
            (p / "methodology").mkdir()
            (p / "methodology" / "CHANGELOG.md").write_text("x\n")
            self.assertIsNone(mod.ledger_rel_for(p), "both, with no runner under methodology/: half-migrated")
            (p / "methodology" / "SESSION_RUNNER.md").write_text("x\n")
            self.assertEqual(mod.ledger_rel_for(p), "methodology/CHANGELOG.md", "the framework anchor decides the tie")
            (p / "SESSION_RUNNER.md").write_text("x\n")
            self.assertIsNone(mod.ledger_rel_for(p), "a runner in both places does not decide it")
            (p / "CHANGELOG.md").unlink()
            self.assertEqual(mod.ledger_rel_for(p), "methodology/CHANGELOG.md",
                             "no tie any more: the ledger is where it is, whatever else is half-moved")


class TestTheLinkRebaseIsInvertibleInBothLayouts(unittest.TestCase):

    LINKS = ("x.md", "docs/x.md", "../x.md", "../../x.md", "../docs/x.md", "./x.md", "a/../b.md", "x.md#frag",
             "#frag", "/abs.md", "https://u.org/p", "mailto:a@b.org", "x%20y.md")

    def rec(self, target):
        return "### 2026-01-01 · [ad hoc] r\n\nsee [t](%s) and `[c](%s)`\n\n" % (target, target)

    def test_the_new_layout_round_trips_every_link_including_one_that_climbs(self):
        for t in self.LINKS:
            r = self.rec(t)
            self.assertEqual(mod.invert_record(mod.transform_record(r, mod.NEW), mod.NEW), r, t)

    def test_the_new_layout_adds_exactly_one_level_to_a_relative_link_and_nothing_to_the_rest(self):
        for t in self.LINKS:
            out = mod.transform_record(self.rec(t), mod.NEW)
            rel = not (t.startswith(("#", "/")) or mod._SCHEME.match(t))
            self.assertIn("[t](%s)" % (("../" + t) if rel else t), out, t)
            self.assertIn("`[c](%s)`" % t, out, "an inline code span is never rewritten")

    def test_a_target_that_starts_with_the_prefix_is_a_refusal_in_the_legacy_layout_and_ordinary_in_the_new(self):
        recs = [self.rec("../../already.md")]
        legacy = mod.Result("x")
        self.assertFalse(mod.check_invertible(recs, legacy))
        self.assertIn("TRANSFORM_NOT_INVERTIBLE", legacy.codes)
        new = mod.Result("x")
        self.assertTrue(mod.check_invertible(recs, new, mod.NEW))
        self.assertNotIn("TRANSFORM_NOT_INVERTIBLE", new.codes)

    def test_a_target_that_climbs_is_left_alone_in_the_legacy_layout_and_rebased_in_the_new(self):
        rec = self.rec("../docs/x.md")
        self.assertEqual(mod.transform_record(rec), rec, "legacy: out of the domain, byte for byte as it was")
        self.assertIn("[t](../../docs/x.md)", mod.transform_record(rec, mod.NEW))

    def test_a_link_resolves_to_the_same_file_from_the_shard_as_from_the_ledger(self):
        for t in ("SESSION_RUNNER.md", "../docs/x.md", "workstreams/A.md", "../../x.md"):
            there = posixpath.normpath(posixpath.join("methodology", t))
            moved = mod.transform_record(self.rec(t), mod.NEW)
            got = re.findall(r"\]\(([^)\s]*)\)", moved)[0]
            self.assertEqual(posixpath.normpath(posixpath.join("methodology/archive", got)), there, t)
        for t in ("SESSION_RUNNER.md", "docs/x.md"):
            got = re.findall(r"\]\(([^)\s]*)\)", mod.transform_record(self.rec(t)))[0]
            self.assertEqual(posixpath.normpath(posixpath.join("docs/archive", got)), posixpath.normpath(t), t)


class TestALedgerUnderMethodology(unittest.TestCase):

    NEW = "methodology/CHANGELOG.md"

    def test_a_dry_run_names_a_shard_under_methodology_archive_and_writes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = new_repo(tmp)
            r = trim_new(p)
            self.assertIn("[DRY_RUN]", r.stdout, r.stdout)
            self.assertIn("methodology/archive/CHANGELOG-through-", r.stdout)
            self.assertNotIn("docs/archive", r.stdout)
            self.assertEqual(sh(p, "git", "status", "--porcelain").stdout.strip(), "")

    def test_write_puts_the_shard_its_proof_and_the_entry_under_methodology_and_nothing_elsewhere(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = new_repo(tmp)
            r = trim_new(p, "--write")
            for code in ("[L1_OK]", "[L2_OK]", "[L3_OK]", "[P1A_OK]", "[WROTE]"):
                self.assertIn(code, r.stdout, r.stdout)
            shard = written_shard(p)
            self.assertIsNotNone(shard, r.stdout)
            self.assertTrue((shard.parent / (shard.name + ".verify.sh")).is_file())
            self.assertFalse((p / "CHANGELOG.md").exists(), "a root ledger must not appear beside the moved one")
            self.assertFalse((p / "docs").exists(), "nothing may be written under docs/ for a methodology/ ledger")
            self.assertEqual(len(re.findall(r"(?m)^### .*Ledger trim:", (p / self.NEW).read_text(encoding="utf-8"))), 1)
            self.assertEqual(sh(p, "git", "log", "--oneline").stdout.count("\n"), 3, "the trimmer must never commit")

    def test_the_pointer_block_and_the_entry_link_relative_to_the_ledgers_own_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = new_repo(tmp)
            trim_new(p, "--write")
            name = written_shard(p).name
            live = (p / self.NEW).read_text(encoding="utf-8")
            self.assertEqual(live.count("](archive/%s)" % name), 2, "the pointer block and the ledger entry each link the shard")
            self.assertEqual(live.count("](archive/%s.verify.sh)" % name), 2, "...and its proof")
            self.assertEqual(live.count("[`methodology/CHANGELOG.md`](CHANGELOG.md)"), 1, "the entry links the live ledger itself")
            self.assertIn("[`methodology/archive/%s`]" % name, live, "the displayed path stays repository-rooted")
            self.assertNotIn("](methodology/", live, "a link written for a root ledger is dead from one level down")
            shard = written_shard(p).read_text(encoding="utf-8")
            self.assertIn("[`methodology/CHANGELOG.md`](../CHANGELOG.md)", shard)

    def test_every_relative_link_in_the_shard_resolves_to_the_file_it_named_in_the_ledger(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = new_repo(tmp)
            trim_new(p, "--write")
            body = written_shard(p).read_text(encoding="utf-8").split("\n---\n", 1)[1]
            seen = set()
            for t in re.findall(r"\]\(([^)\s]*)\)", body):
                if t.startswith("#") or mod._SCHEME.match(t):
                    continue
                seen.add(posixpath.normpath(posixpath.join("methodology/archive", t)))
            self.assertEqual(seen, {"methodology/SESSION_RUNNER.md", "docs/x.md"}, seen)

    def test_the_generated_proof_passes_before_the_commit_after_it_and_from_a_clone(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = new_repo(tmp)
            trim_new(p, "--write")
            v = str(written_shard(p)) + ".verify.sh"
            pre = sh(p, "bash", v)
            self.assertIn("OK: L1, L2/front-matter, L3 hold", pre.stdout, pre.stdout)
            sh(p, "git", "add", "-A")
            sh(p, "git", "commit", "-qm", "trim")
            post = sh(p, "bash", v)
            self.assertIn("OK: L1, L2/front-matter, L3 hold", post.stdout, post.stdout)
            self.assertIn("the trim commit", post.stdout)
            clone = Path(tmp) / "clone"
            self.assertEqual(sh(tmp, "git", "clone", "-q", "--no-local", str(p), str(clone)).returncode, 0)
            from_clone = sh(clone, "bash", "methodology/archive/" + written_shard(p).name + ".verify.sh")
            self.assertEqual(from_clone.returncode, 0, from_clone.stdout)
            self.assertIn("OK: L1, L2/front-matter, L3 hold", from_clone.stdout)

    def test_the_proof_goes_RED_when_a_shard_is_tampered_with_or_a_climbing_link_is_rebased_wrongly(self):
        """The proof compares MODULO the uniform prefix, in both layouts, so a link left un-rebased in the shard
        is not something it can see (the inverse leaves it alone and it equals the original). That is why
        test_every_relative_link_in_the_shard_resolves... exists. What it CAN see, and must: an edited record, and
        a rebase that is one level short on a link that already climbed."""
        edits = (("a tampered record", lambda t: re.sub(r"(\[ad hoc\] entry \d+)", r"\1 TAMPERED", t, count=1)),
                 ("a climbing link rebased one level short", lambda t: t.replace("](../../docs/x.md)", "](../docs/x.md)", 1)))
        for what, edit in edits:
            with self.subTest(what):
                with tempfile.TemporaryDirectory() as tmp:
                    p = new_repo(tmp)
                    trim_new(p, "--write")
                    shard = written_shard(p)
                    before = shard.read_text(encoding="utf-8")
                    after = edit(before)
                    self.assertNotEqual(after, before, "control: the edit must change the shard")
                    shard.write_text(after, encoding="utf-8")
                    v = sh(p, "bash", str(shard) + ".verify.sh")
                    self.assertIn("FAIL:", v.stdout, v.stdout)
                    self.assertNotEqual(v.returncode, 0)

    def test_trimming_handoffs_writes_its_entry_into_the_moved_changelog(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = make_handoff_repo(tmp)
            to_new_layout(p)
            r = run_trim(p, "--file", "methodology/HANDOFFS.md", "--write", "--today", "2026-02-01")
            self.assertIn("[WROTE]", r.stdout, r.stdout)
            self.assertIsNotNone(written_shard(p, "HANDOFFS"), r.stdout)
            cl = (p / self.NEW).read_text(encoding="utf-8")
            self.assertIn("Ledger trim: `methodology/HANDOFFS.md` → `methodology/archive/HANDOFFS-through-", cl)
            self.assertFalse((p / "CHANGELOG.md").exists())
            v = sh(p, "bash", str(written_shard(p, "HANDOFFS")) + ".verify.sh")
            self.assertIn("OK: L1, L2/front-matter, L3 hold", v.stdout, v.stdout)

    def test_a_link_that_starts_with_the_legacy_prefix_is_ordinary_in_the_new_layout(self):
        """A project in a subdirectory of a bigger repository links a sibling project with ../../ . In the legacy
        layout that is a refusal (it begins with the prefix, so the rebase would not invert); under methodology/ the
        prefix is one level, the link is ordinary, and the trim must write it and prove it."""
        with tempfile.TemporaryDirectory() as tmp:
            p = new_repo(tmp)
            f = p / self.NEW
            f.write_text(f.read_text(encoding="utf-8").replace("[abs](https://example.com/a)",
                                                               "[shared](../../shared/y.md), [abs](https://example.com/a)"),
                         encoding="utf-8")
            sh(p, "git", "add", "-A")
            sh(p, "git", "commit", "-qm", "a link into a sibling project")
            r = trim_new(p, "--write")
            self.assertIn("[WROTE]", r.stdout, r.stdout)
            self.assertNotIn("TRANSFORM_NOT_INVERTIBLE", r.stdout)
            self.assertIn("](../../../shared/y.md)", written_shard(p).read_text(encoding="utf-8"))
            v = sh(p, "bash", str(written_shard(p)) + ".verify.sh")
            self.assertIn("OK: L1, L2/front-matter, L3 hold", v.stdout, v.stdout)

    def test_the_ledger_under_methodology_gets_the_class_a_arm(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = new_repo(tmp)
            out = run_trim(p, "--file", self.NEW, "--check").stdout
            self.assertIn("Class A archive threshold", out, out)

    def test_the_rollback_line_keeps_the_live_files_and_the_shard_files_apart(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = new_repo(tmp)
            r = trim_new(p, "--write")
            name = written_shard(p).name
            self.assertIn("Rollback:  git checkout -- methodology/CHANGELOG.md && rm -f "
                          "methodology/archive/%s methodology/archive/%s.verify.sh" % (name, name), r.stdout)


class TestALayoutTheTrimmerWillNotGuess(unittest.TestCase):

    def test_a_ledger_in_both_places_with_no_runner_under_methodology_is_refused_naming_both(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = new_repo(tmp, runner=False, product=True)
            before = sh(p, "git", "status", "--porcelain").stdout
            r = trim_new(p, "--write")
            self.assertIn("[LAYOUT_HALF_MIGRATED]", r.stdout, r.stdout)
            self.assertIn("methodology/CHANGELOG.md", r.stdout)
            self.assertNotIn("[WROTE]", r.stdout)
            self.assertEqual(sh(p, "git", "status", "--porcelain").stdout, before)

    def test_a_tie_the_framework_anchor_decides_trims_the_methodology_ledger_and_leaves_the_root_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = new_repo(tmp, product=True)
            root_before = (p / "CHANGELOG.md").read_bytes()
            r = trim_new(p, "--write")
            self.assertIn("[WROTE]", r.stdout, r.stdout)
            self.assertNotIn("[LAYOUT_HALF_MIGRATED]", r.stdout)
            self.assertEqual((p / "CHANGELOG.md").read_bytes(), root_before, "the project's own changelog is not the ledger")
            self.assertIsNotNone(written_shard(p))

    def test_a_runner_at_the_root_and_under_methodology_does_not_decide_the_tie(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = new_repo(tmp, product=True)
            (p / "SESSION_RUNNER.md").write_text("the old runner\n", encoding="utf-8")
            sh(p, "git", "add", "-A")
            sh(p, "git", "commit", "-qm", "a stale root runner")
            r = trim_new(p, "--write")
            self.assertIn("[LAYOUT_HALF_MIGRATED]", r.stdout, r.stdout)
            self.assertNotIn("[WROTE]", r.stdout)


class TestTheHistoryAcrossTwoArchiveDirectories(unittest.TestCase):
    """The archive moves LAST: a project whose ledger already moved still holds the shards its legacy
    trims wrote under docs/archive/. They are its history, and a new shard's name must not reuse theirs."""

    def legacy_then_moved(self, tmp):
        p = make_repo(tmp)
        r = run_trim(p, "--file", "CHANGELOG.md", "--write", "--today", "2026-02-01")
        self.assertIn("[WROTE]", r.stdout, r.stdout)
        sh(p, "git", "add", "-A")
        sh(p, "git", "commit", "-qm", "legacy trim")
        to_new_layout(p)
        with_parent_link(p)
        return p

    def test_the_trigger_counts_the_shards_of_both_directories_oldest_first(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = self.legacy_then_moved(tmp)
            self.assertEqual(len(mod.archive_events(p, CL, mod.NEW)), 1, "the legacy shard is this ledger's history")
            self.assertEqual(len(mod.archive_events(p, CL)), 1, "the legacy view still reads docs/archive")
            r = trim_new(p, "--write", "--cut", "5", "--force")
            self.assertIn("[WROTE]", r.stdout, r.stdout)
            sh(p, "git", "add", "-A")
            sh(p, "git", "commit", "-qm", "new trim")
            ev = mod.archive_events(p, CL, mod.NEW)
            self.assertEqual([e[3].split("/")[:2] for e in ev], [["docs", "archive"], ["methodology", "archive"]])

    def test_the_trigger_reads_a_shard_the_new_layout_wrote(self):
        """evaluate_trigger asks archive_events with the ledger's own layout; with the legacy view only the shard a
        new-layout trim wrote would be invisible, and SRF would read 'no prior archive' forever."""
        with tempfile.TemporaryDirectory() as tmp:
            p = new_repo(tmp)
            self.assertIn("[SRF_UNDEFINED]", run_trim(p, "--file", "methodology/CHANGELOG.md", "--check").stdout)
            trim_new(p, "--write")
            sh(p, "git", "add", "-A")
            sh(p, "git", "commit", "-qm", "trim")
            out = run_trim(p, "--file", "methodology/CHANGELOG.md", "--check").stdout
            self.assertNotIn("[SRF_UNDEFINED]", out, out)
            self.assertIn("[SRF]", out, out)

    def test_a_shard_name_taken_in_its_own_directory_is_disambiguated_as_before(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = new_repo(tmp)
            name = re.search(r"(methodology/archive/CHANGELOG-through-[0-9-]+\.md)", trim_new(p).stdout).group(1)
            (p / name).write_text("a frozen shard\n", encoding="utf-8")
            r = trim_new(p)
            self.assertIn("[SHARD_NAME_DISAMBIGUATED]", r.stdout, r.stdout)
            self.assertRegex(r.stdout, r"CHANGELOG-through-[0-9-]+-2\.md")

    def test_a_shard_name_taken_in_the_other_directory_is_not_reused(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = new_repo(tmp)
            name = re.search(r"(methodology/archive/CHANGELOG-through-[0-9-]+\.md)", trim_new(p).stdout).group(1)
            old = p / "docs" / "archive" / posixpath.basename(name)
            old.parent.mkdir(parents=True, exist_ok=True)
            old.write_text("a frozen shard of the legacy layout\n", encoding="utf-8")   # on disk is the test: no commit, so no P1 finding
            r = trim_new(p)
            self.assertIn("[SHARD_NAME_DISAMBIGUATED]", r.stdout, r.stdout)
            self.assertIn("methodology/archive/CHANGELOG-through-", r.stdout)
            self.assertRegex(r.stdout, r"CHANGELOG-through-[0-9-]+-2\.md")

    def test_the_legacy_directory_is_untouched_by_a_trim_in_the_new_layout(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = self.legacy_then_moved(tmp)
            before = {f.name: f.read_bytes() for f in (p / "docs" / "archive").iterdir()}
            self.assertTrue(before, "control: the legacy shard and its proof exist")
            trim_new(p, "--write", "--cut", "5", "--force")
            self.assertEqual({f.name: f.read_bytes() for f in (p / "docs" / "archive").iterdir()}, before)


class TestZonePinningInTheNewLayout(unittest.TestCase):
    """L2 must still see the footer when a shard carries it, and in the new layout the footer arrives there
    rebased by ONE level: a check that inverts with the legacy prefix would not recognise it."""

    def test_a_footer_swept_into_a_new_layout_shard_is_found_and_the_legacy_inversion_would_miss_it(self):
        z = mod.classify_zones(SYNTHETIC_CHANGELOG, CL, mod.Result("x"))
        self.assertIn("](docs/RELEASE_HISTORY.md)", z.footer, "control: a rebasable link in the footer")
        shard = "shard body\n" + mod.transform_record(z.footer, mod.NEW)
        self.assertIn("](../docs/RELEASE_HISTORY.md)", shard)
        r = mod.Result("x")
        self.assertFalse(mod.assert_L2(z, z.front + "PTR\n", z.footer, shard, ["PTR\n"], [], r, mod.NEW))
        self.assertIn("L2_FOOTER_MOVED", r.codes)
        legacy = mod.Result("x")
        self.assertTrue(mod.assert_L2(z, z.front + "PTR\n", z.footer, shard, ["PTR\n"], [], legacy),
                        "narrowed: read with the legacy prefix, the same shard is not recognised")


class TestReverifyAcrossTheLayouts(unittest.TestCase):

    def test_a_committed_shard_in_the_new_layout_is_re_derived(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = new_repo(tmp)
            trim_new(p, "--write")
            sh(p, "git", "add", "-A")
            sh(p, "git", "commit", "-qm", "trim")
            ok = run_trim(p, "--reverify", written_shard(p).relative_to(p).as_posix())
            self.assertEqual(ok.returncode, 0, ok.stdout)
            self.assertIn("[REVERIFY_VERDICT] exit 0", ok.stdout)
            self.assertIn("ledger methodology/CHANGELOG.md", ok.stdout)

    def test_a_tampered_shard_in_the_new_layout_is_not(self):
        """Before the commit: after it the proof reads the COMMITTED shard from the trim commit."""
        with tempfile.TemporaryDirectory() as tmp:
            p = new_repo(tmp)
            trim_new(p, "--write")
            shard = written_shard(p)
            rel = shard.relative_to(p).as_posix()
            self.assertEqual(run_trim(p, "--reverify", rel).returncode, 0, "control: untampered, it re-derives")
            shard.write_text(re.sub(r"(\[ad hoc\] entry \d+)", r"\1 TAMPERED", shard.read_text(encoding="utf-8"), count=1),
                             encoding="utf-8")
            bad = run_trim(p, "--reverify", rel)
            self.assertNotEqual(bad.returncode, 0, bad.stdout)

    def test_a_prefix_of_the_other_layouts_depth_is_refused_by_name(self):
        """The refusal of a frozen proof whose PREFIX is not the one this tool writes asks the ledger's own
        layout: under methodology/ the climb is "../", so "../../" there is the legacy depth."""
        with tempfile.TemporaryDirectory() as tmp:
            p = new_repo(tmp)
            trim_new(p, "--write")
            sh(p, "git", "add", "-A")
            sh(p, "git", "commit", "-qm", "trim")
            shard = written_shard(p)
            proof = shard.with_name(shard.name + ".verify.sh")
            text = proof.read_text(encoding="utf-8")
            self.assertIn('PREFIX = "../"', text)
            proof.write_text(text.replace('PREFIX = "../"', 'PREFIX = "../../"'), encoding="utf-8")
            r = run_trim(p, "--reverify", shard.relative_to(p).as_posix())
            self.assertEqual(r.returncode, 3, r.stdout)
            self.assertIn("[REVERIFY_NOT_LIFTABLE]", r.stdout)
            self.assertIn('PREFIX is "../../"', r.stdout)
            self.assertIn('writes "../"', r.stdout)
            self.assertNotIn("[REVERIFY_VERDICT]", r.stdout, "a refusal is not a verdict")

    def test_a_legacy_shard_is_still_re_derived_with_the_legacy_prefix(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = make_repo(tmp)
            run_trim(p, "--file", "CHANGELOG.md", "--write", "--today", "2026-02-01")
            sh(p, "git", "add", "-A")
            sh(p, "git", "commit", "-qm", "trim")
            rel = written_shard(p, where="docs/archive").relative_to(p).as_posix()
            ok = run_trim(p, "--reverify", rel)
            self.assertEqual(ok.returncode, 0, ok.stdout)

    def _moved(self, tmp, dest):
        """A legacy trim, committed, then its ledger, shard and proof moved by `git mv` in a commit of
        their own, the shard and its proof into `dest`: what bin/migrate-layout does when dest is
        methodology/archive. Returns (repo, the shard's path now, the path its proof names)."""
        p = make_repo(tmp)
        run_trim(p, "--file", "CHANGELOG.md", "--write", "--today", "2026-02-01")
        sh(p, "git", "add", "-A")
        sh(p, "git", "commit", "-qm", "trim")
        old = written_shard(p, where="docs/archive").relative_to(p).as_posix()
        new = "%s/%s" % (dest, Path(old).name)
        (p / dest).mkdir(parents=True, exist_ok=True)
        (p / "methodology").mkdir(exist_ok=True)
        sh(p, "git", "mv", "CHANGELOG.md", "methodology/CHANGELOG.md")
        sh(p, "git", "mv", old, new)
        sh(p, "git", "mv", old + ".verify.sh", new + ".verify.sh")
        sh(p, "git", "commit", "-qm", "move")
        return p, new, old

    def test_a_shard_moved_into_methodology_archive_is_re_derived(self):
        """Every shard bin/migrate-layout moved read exit 3 [REVERIFY_SHARD_MISMATCH], because the frozen
        proof names the shard where the trim wrote it (docs/archive/) and the shard now sits in
        methodology/archive/. That move, and only that one, is the same shard: it is re-derived against
        the paths the proof names, and the move is said."""
        with tempfile.TemporaryDirectory() as tmp:
            p, new, old = self._moved(tmp, "methodology/archive")
            r = run_trim(p, "--reverify", new)
            self.assertEqual(r.returncode, 0, r.stdout)
            self.assertIn("[REVERIFY_VERDICT] exit 0", r.stdout)
            self.assertIn("[REVERIFY_SHARD_MOVED]", r.stdout)
            self.assertIn(old, r.stdout, "the note names where the proof says the shard was written")
            self.assertNotIn("[REVERIFY_SHARD_MISMATCH]", r.stdout)

    def test_a_shard_of_the_same_name_anywhere_else_is_still_refused(self):
        """CONTROL: the allowance is the migration's one move, not a match by file name."""
        with tempfile.TemporaryDirectory() as tmp:
            p, new, old = self._moved(tmp, "elsewhere/archive")
            r = run_trim(p, "--reverify", new)
            self.assertEqual(r.returncode, 3, r.stdout)
            self.assertIn("[REVERIFY_SHARD_MISMATCH]", r.stdout)
            self.assertNotIn("[REVERIFY_VERDICT]", r.stdout)


class TestTheLegacyLayoutIsByteForByteWhatItWas(unittest.TestCase):
    """The shard head, the pointer block and the ledger entry were captured from the 1.7.0 tool and hold on
    this one; the proof template is compared with a frozen copy of the template as the tool wrote it before
    this phase, 1.9.0's with the change issue #97 made to the proof's walk applied (its header names the
    build that wrote it, v1.9.1, a version no release carries).
    Frozen proofs are never touched; this is the guarantee that a trim in the layout every adopter has
    today writes what it always wrote."""

    SPAN = LEGACY_SPAN
    P = LEGACY_SHARD

    def test_the_shard_head_and_its_rebased_records(self):
        got = mod.build_shard(CL, "CHANGELOG.md", self.P, LEGACY_RECORDS, self.SPAN, "2026-01-01")
        self.assertEqual(got, GOLD_SHARD)
        self.assertEqual(mod.transform_record(LEGACY_RECORDS[0]), GOLD_REBASED)
        self.assertEqual(mod.transform_record(LEGACY_RECORDS[0], mod.LEGACY), GOLD_REBASED)

    def test_the_pointer_block_links_are_repository_rooted(self):
        got = mod.build_pointer_block(CL, self.P, self.P + ".verify.sh", 1, self.SPAN, "CHANGELOG.md")
        self.assertEqual(got, GOLD_POINTER.replace("@VER@", mod.TRIM_VERSION))

    def test_the_ledger_entry(self):
        got = mod.build_ledger_entry("CHANGELOG.md", self.P, self.P + ".verify.sh", 1, self.SPAN, 1000, 500, "2026-02-01")
        self.assertEqual(got, GOLD_ENTRY.replace("@VER@", mod.TRIM_VERSION))

    def test_the_proof_template_differs_from_1_9_0_in_its_parameter_lines_only(self):
        old = FIXTURE_PROOF_TEMPLATE.read_text(encoding="utf-8")
        new = mod.build_verify(CL, "CHANGELOG.md", self.P)

        def norm(t):
            t = re.sub(r"methodology_trim\.py v\d+\.\d+\.\d+", "methodology_trim.py vX", t)
            t = re.sub(r'(?m)^PREFIX = .*$', "PREFIX = <parameter>", t)
            t = re.sub(r'(?m)^PARENT_LINKS = .*\n', "", t)
            t = re.sub(r'(?m)^(def indomain\(t\):\n)    return .*$', r"\1    return <parameter>", t)
            return t
        self.assertEqual(norm(new), norm(old))
        self.assertIn('PREFIX = "../../"', new)
        self.assertIn("PARENT_LINKS = False", new)

    def test_a_new_layout_proof_carries_the_new_parameters(self):
        new = mod.build_verify(CL, "methodology/CHANGELOG.md", "methodology/archive/CHANGELOG-through-2026-01-01.md")
        self.assertIn('PREFIX = "../"', new)
        self.assertIn("PARENT_LINKS = True", new)
        self.assertNotIn('PREFIX = "../../"', new)


if __name__ == "__main__":
    unittest.main(verbosity=2)
