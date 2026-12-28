#!/usr/bin/env python3
"""methodology_trim.py — the ledger trimmer.

Moves the oldest records out of a grow-and-must-be-read ledger into a frozen shard under
`docs/archive/`, and refuses to do it unless the move is provably lossless.

Implements the ledger-trimmer design (S35). `bin/sync` installs this file at your project root
and does NOT install that design, a working document for the tool's authors rather than something
an adopter operates. It is `docs/planning/ledger-trimmer-design.md` in the rmsharp/methodology
fork, linked here at the commit that last changed it, so the link cannot drift:
https://github.com/rmsharp/methodology/blob/979dc7382702be0963b0534846e3dd23d5b6d4ca/docs/planning/ledger-trimmer-design.md
The design is the spec and this file does not re-open it; whoever changes this module reads its
§2 (the three-zone record model), §4 (the three assertions) and §5 (the trigger) first. Nothing
mechanical protects this reference: `bin/check-links` validates only the distributed *markdown*,
so a dangling citation inside this module is never reported.

WHY THREE ASSERTIONS AND NOT ONE
    The manual procedure this replaces proved whole-file byte identity under concatenation, and
    that proof passed while a paragraph was silently lost (`020ba3f` — the pre-v3.0 scope footer
    of the root CHANGELOG, still missing today). It *had* to pass: moving a paragraph from the
    live file into the shard is exactly byte-preserving under concatenation. So:

      L1  concatenation identity, scoped to the RECORDS zone   — is every record byte still somewhere?
      L2  zone pinning                                          — is every byte still in the RIGHT file?
      L3  record partition, per record, by identity+order+bytes — was it a pure move, or a move plus an edit?

    None of the three is the whole-file check, and that is deliberate: the unscoped whole-file form
    is unsatisfiable on any run that regenerates the pointer (design §4.2).

RE-DERIVING AN OLD PROOF
    A generated `.verify.sh` is frozen, so a later fix to the template never reaches it. `--reverify
    <shard>` runs TODAY'S template over the grammar lifted out of the shard's frozen proof and prints
    that verdict, read-only and under a banner saying it is not the artifact that was shipped.

DEFAULTS THAT ARE INVERTED ON PURPOSE
    Dry run is the default; `--write` is required to touch anything. The tool never commits, and
    it never runs `git mv` (design P2): a trim writes a new shard and edits the live ledger in
    place, so the ledger keeps its path and its history.

Python 3 stdlib only, cross-platform — this file is destined for adopter roots (design §6.1).
"""

from __future__ import annotations

import argparse
import ast
import collections
import datetime
import os
import posixpath
import re
import subprocess
import sys
from pathlib import Path

TRIM_VERSION = "1.10.1"  # 1.10.1: issue #97 -- the proof took the NEWEST commit that added the shard
                         # for the trim commit, so a shard deleted and restored was judged against
                         # the restore commit, and a trim that had lost a record printed OK. The
                         # proof now judges the newest change that took records out of the ledger and
                         # put them in the shard: the working tree against HEAD first, then each
                         # commit that added the shard. The OLDEST add, the other obvious choice,
                         # judges the reverted trim when a trim is reverted and written again under
                         # the same name (an uncommitted rewrite was already judged that way). With
                         # no such change the proof FAILS -- a shard first added by a merge commit, or
                         # added after its records had left the ledger, printed OK having compared
                         # nothing -- and in a shallow clone that is exit 3. The walk sets
                         # log.follow=false: under log.follow=true git read a new shard as a copy of
                         # the ledger and a lossless trim could not be proved. Proofs already written
                         # keep the old walk; `--reverify` applies this one. Patch, not minor: no new
                         # finding code, and a trim writes what it wrote, its proof apart.
                         #
                         # 1.10.0: a ledger
                         # may sit under methodology/. Where a shard goes and how a link is rebased now come
                         # from the DIRECTORY of the ledger being trimmed (`layout_for`): a root ledger keeps
                         # docs/archive/ and the two-level prefix, exactly as before and byte for byte; a
                         # ledger under methodology/ writes methodology/archive/ and climbs one
                         # level, and a link target that already starts with ../ is ordinary there (the
                         # ledger is one level down and a project file is exactly such a link), so the
                         # rebase stays invertible. The action ledger is found by the embedded layout
                         # resolver, whose framework-anchor tie rule needs no request, and a half-migrated tree is refused
                         # by name (LAYOUT_HALF_MIGRATED). The trigger reads the shards of BOTH archive
                         # directories, since the archive moves last, and a shard name is never reused
                         # across them. `--reverify` needs no new lift: the layout comes from the lifted
                         # LIVE path. Minor, not patch: a new finding code and a second output location.
                         # What a trim in the legacy layout WRITES is unchanged.
                         # `--reverify` also reads a shard that the move into methodology/ carried from
                         # the legacy archive directory to the new one: its frozen proof names the
                         # shard where the trim wrote it, so every moved shard was refused (exit 3,
                         # [REVERIFY_SHARD_MISMATCH]). That one move, same name, is now the same shard,
                         # re-derived against the paths the proof names and said
                         # ([REVERIFY_SHARD_MOVED]); any other difference is still refused.
                         #
                         # 1.9.0: issue #93, FRONTIER_FRONT_MATTER_UNCOMMITTED -- a third write-time warning, beside
                         # FRONTIER_PENDING_STUB and FRONTIER_FINALIZE_UNCOMMITTED. The proof's L2 requires every
                         # non-blank line of the parent's front matter to survive in the trim commit, while the
                         # writer's own L2 compares the working tree before and after its run, so an edit above
                         # the first record that is uncommitted when the trimmer runs is invisible to the writer
                         # and ends the proof red ("L2 FRONT MATTER lost") if it lands in the trim commit, after
                         # the writer printed L2_OK. The maintainer saw it with an ACTIVE TASK edit in a notes file;
                         # the rule is general, so the guard is. It runs the proof's own test (whole-line
                         # membership, blank lines skipped, a declared regenerated field's own value excused), so
                         # an edit that only adds lines, a reorder and converted line endings are silent. Advisory,
                         # exit 0, nothing refused. Minor, not patch: a new finding code.
                         #
                         # 1.8.3: issue #93, the maintainer's follow-ups on the merged pull request -- wording only,
                         # patch not minor: no new finding code, and no exit code or verdict changes. (1) The
                         # `--reverify` STUB_PATTERN substitution says which of two cases a shard is in: the ledger
                         # table has NO ENTRY for the live basename (a project's own ledger), or its entry declares
                         # no stub marker (CHANGELOG.md, on purpose); the old sentence said "declares none" for
                         # both. (2) The PREFIX refusal says the proof "was written for a different layout", not
                         # that its links were "rebased for a different depth": the adopter whose proofs carry
                         # "../" moved its ledgers under methodology/. (3) Exit 3 is described as every no-verdict
                         # case: the `unfinished` comment, the `--reverify` legend and FRAMEWORK_APPARATUS.md name
                         # the unreadable working-tree file, the failed history walk and the unreachable repository
                         # root as well as an unreadable ref or object, and say that a proof frozen before 1.8.1
                         # exits 1 where git cannot read the commit or object.
                         #
                         # 1.8.2: issue #93, the maintainer's review of the pull request -- correctness
                         # fixes to what the tool writes and reads, patch not minor, no new finding code.
                         # (1) Exit 3 is for a ref or an object the clone CANNOT READ. A path that is
                         # absent from a commit (or a working tree) it CAN read is a FAIL at exit 1, as
                         # in 1.5.0: a trim commit that also deleted the live ledger had read 3, "the proof
                         # did not finish", which called a total loss "no verdict".
                         # (2) The proof's Python runs isolated (`python3 -I -`): with `python3 -` the
                         # working directory is first on the import path, so a module planted at the
                         # repository root (`difflib.py`, `subprocess.py`) ran inside the proof and the
                         # verdict was still exit 0; `--reverify` runs a proof on a tree someone else
                         # handed you. Frozen proofs keep `python3 -`; `--reverify` renders today's.
                         # (3) HANDOFFS.md's stub marker is scoped to the receipt's own fence: a complete
                         # receipt with a `status: pending` line elsewhere in its record (commentary, a
                         # second fenced block) was read as a stub, so a real loss from it was labelled a
                         # recognised stub finalize at exit 4. A proof frozen before this carries the old
                         # marker, and `--reverify` lifts what the proof carries.
                         # (4) `--reverify` refuses a frozen proof whose PREFIX is not the template's
                         # `../../` (exit 3, by name). It lifted every grammar line but that one, so a
                         # proof written for another depth, passing as written, read exit 1 here.
                         # (5) `--reverify` refuses a CR or a NUL in the lifted RECORD_START: a CR made
                         # the spliced proof a SyntaxError that bash reported as exit 1, the FAIL code,
                         # and a NUL crashed `--reverify` itself with a traceback.
                         # (6) The frontier note and the record-0 diff are printed only when every other
                         # record is byte-identical and in order (`others_intact`, the condition the stub
                         # label already needed); an edit to record 0 beside a reorder printed both and
                         # said nothing of the reorder. Otherwise a note says the others moved.
                         # (7) The timing rule is the one the proof enforces, no stronger: give the trim
                         # a commit of its own, never in the same commit that edits record 0. 1.6.0 to
                         # 1.8.1 said to trim only while record 0 is complete (before the claim or after
                         # the finalize), and FRONTIER_PENDING_STUB advised against a trim committed on
                         # its own while record 0 is a stub, which passes. Wording only: no verdict moves.
                         # (8) Found while testing (1), not in the review: the walk that finds the trim
                         # commit (`git log --diff-filter=A`) had its failure ignored, so a walk that
                         # FAILED read as "the shard is not in history yet" and a committed trim was
                         # proved against a working tree equal to HEAD, printing OK having compared
                         # nothing (present since 1.5.0). A failed walk is now exit 3.
                         #
                         # 1.8.1: issue #93, the abort code -- a proof that could not read an
                         # artifact from git ended in `sys.exit("verify: cannot read ...")`, which
                         # prints the text and exits 1, the FAIL code, so a proof that had compared
                         # nothing read as a trim that lost something (seen once in a 54-shard
                         # `--reverify` sweep over a partial clone: one blob fetch failed and the
                         # shard read FAIL; exit 0 on the re-run). Every abort before the checks --
                         # a `git show` that fails, a live or shard file that cannot be read -- now
                         # prints its reason to stderr and exits 3: the code the shell head already
                         # uses when it cannot reach the repository root, and the code the legend
                         # of `--reverify` gives "the proof did not finish". Patch, not minor: no
                         # verdict on any readable tree changes, frozen proofs keep their bytes, and
                         # `--reverify` renders today's template, so it reads 3 where a frozen
                         # script read 1.
                         #
                         # 1.8.0: issue #93, the proof prints the record-0 diff -- whenever the
                         # frontier was edited in the trim commit (exit 4 or exit 1) the generated proof, and so
                         # `--reverify`, prints a unified diff of record 0 against the record that
                         # replaced it, so a reader can judge in seconds what the proof cannot. Minor,
                         # not patch: new proof output. No verdict and no exit status changes.
                         #
                         # 1.7.0: issue #93, cause 3 — a proof is a FROZEN artifact, so a fix to the
                         # template (1.5.1's whole-line `leaked`, 1.6.0's stub label) never reaches a
                         # proof already written, and an adopter holds red proofs of lossless trims
                         # with no way to ask what today's template says. `--reverify <shard>` lifts
                         # LIVE, SHARD and the record grammar out of the shard's frozen `.verify.sh`,
                         # fills THIS tool's template with them, runs it, and prints the verdict under
                         # a banner that says it is a claim about today's logic and not the artifact
                         # that was shipped. It writes nothing and leaves the frozen proof alone. Its
                         # exit status is the proof's own (0 holds, 1 a FAIL, 4 a recognised stub
                         # finalize) or 3 for a shard it will not re-derive. A line that is not in the
                         # exact form the template writes is REFUSED by name: the lifted text is spliced
                         # into a shell assignment and into Python the proof then executes, so the
                         # flag is safe to point at a tree you do not trust. A frozen proof that
                         # predates a line gets today's value (the stub marker from the ledger table
                         # by live basename; no regenerated fields), and the banner says so. Minor,
                         # not patch: a new flag, new finding codes, a new exit-3 path. What the tool
                         # WRITES is unchanged (`build_verify` is `render_verify` over a spec).
                         #
                         # 1.6.0: issue #93, cause 1 — a commit that FINALIZES a session's pending claim
                         # stub and trims in the same breath made the proof read record 0 as EDITED
                         # and end red with nothing lost (BL-27 refused to excuse it: a real loss can
                         # have that shape). The proof can now tell the stub shape from the loss
                         # shape. A ledger spec may declare `stub_marker` (HANDOFFS.md: a line
                         # `status: pending`; CHANGELOG.md declares none, because a committed entry
                         # there is never edited in place), it travels in the proof as STUB_PATTERN
                         # beside REGEN_PATTERNS, and a frontier edit whose pre-trim record 0 matches
                         # it, whose replacement no longer does, with L2 holding and every other
                         # record byte-identical and in order, prints a labelled FAIL INSTEAD of the
                         # generic L1/L3 pair and exits 4. Still a FAIL by design; every near-miss
                         # keeps exit 1. The writer also WARNS before the bad state is committed:
                         # two advisory findings (no exit code, nothing refused),
                         # FRONTIER_PENDING_STUB (record 0 still carries the marker when the trimmer
                         # runs) and FRONTIER_FINALIZE_UNCOMMITTED (HEAD's record 0 was a stub that
                         # the working tree no longer holds), each stating the timing rule: trim
                         # while record 0 is complete, before the claim or after the finalize is
                         # committed, never in the same commit. Minor, not patch: a new exit status,
                         # two new finding codes and a new LedgerSpec field. The note a bundled
                         # frontier edit prints no longer calls bundling "this repository's own
                         # practice" (a trim earns its own commit) and states the timing rule, which
                         # FRAMEWORK_APPARATUS.md now states in the same words. Proofs already
                         # written are frozen artifacts and do not change.
                         #
                         # 1.5.1: issue #93 — the GENERATED .verify.sh's L2 "leaked" clause compared by
                         # substring (`ln in sfront or ln in "".join(sr)`), so an archived record that
                         # merely QUOTED a front-matter line mid-line (in backticks, inside a longer
                         # line) read as that line having travelled into the shard: a false red on a
                         # lossless trim. It now tests membership in the sets of WHOLE lines, which is
                         # what a migration moves; the `> 24` length filter is kept, and a whole-line
                         # copy into the shard (its front matter or a record) still fails. No new
                         # finding code and no exit-status change: patch, not minor — a correctness
                         # fix to what the tool WRITES, the class of 1.1.2 and 1.1.3. Proofs already
                         # written are frozen artifacts and do not change.
                         #
                         # 1.5.0: Phase C2 — the Class A archive threshold, and the byte budget
                         # raised to meet it. An adopter's ROOT CHANGELOG.md/HANDOFFS.md now fires
                         # at 196,608 B instead of 65,536 and cuts back to 98,304 instead of
                         # 32,768, so a ledger that reported FIRES yesterday can report
                         # NOTHING_TO_DO today and a trim that does run archives fewer records.
                         # A NESTED ledger of the same name is unchanged: it keeps the 56,750 B
                         # one-read arm, which is new behaviour where before all paths were equal.
                         # The TRIGGER_READ row's text changes shape for a root ledger. Changed
                         # behaviour on a distributed tool, no finding code removed: MINOR.
                         #
                         # 1.4.0: Phase B — the read cap is RE-DENOMINATED from lines onto bytes,
                         # and the line RATE is removed rather than re-tuned. Two finding codes
                         # change on the CLI (TRIGGER_LINES and LINE_METRIC_ABSTAINS are gone,
                         # TRIGGER_READ replaces them), `stops()` loses its rate arms and
                         # LINE_FIRE_BELOW/LINE_STOP_ABOVE are deleted, so an adopter's next trim
                         # can cut to a different depth than it would have yesterday. New finding
                         # code and changed behaviour on a distributed tool: MINOR, not patch.
                         # READ_CAP_LINES' third job (seed plausibility) keeps the value 2000
                         # under its own name, SEED_PLAUSIBLE_MAX_LINES — no behaviour change.
                         # 1.3.0: BL-41 — the shard name is derived from a RECORD DATE while
                         # the cut is POSITIONAL, so it is NOT injective: whenever two records share
                         # a date, distinct cuts derive one name. The write-once rule then refused
                         # every admissible cut, and the tool's own advice ("Disambiguate with
                         # --cut") had no solution — that date both selects the records AND becomes
                         # the key, so there is no second knob. A live ledger sat 14,317 B over its
                         # ceiling with no reachable remedy. A taken name is now DISAMBIGUATED with
                         # a numeric suffix instead of refused. MINOR: nothing is ever overwritten
                         # (write-once is unchanged, and still REFUSES past SHARD_SUFFIX_MAX), but
                         # a run that previously exited 2 now writes a shard, and its name can
                         # carry a suffix — so a reader comparing two archives must be able to tell
                         # which rule each ran under.
                         #
                         # 1.2.0: BL-36 — the GENERATED .verify.sh identified the records the trim
                         # COMMIT added by a constant baked in at generation time (`INJECTED`, a
                         # 0/1 flag) and skipped that many POSITIONS. A commit bundling any second
                         # ledger write therefore failed by construction with zero data loss — four
                         # of this repo's six shipped proofs did. The injected set is now measured
                         # from record CONTENT at verification time and `INJECTED` is gone from the
                         # template. MINOR, not patch: what a generated proof reports changes (a
                         # bundled add is no longer a failure; missing/added records are named), so
                         # a reader comparing two proofs must be able to tell which rules each ran
                         # under. Losses, edits and reorders still fail, unchanged.
                         #
                         # 1.1.3: BL-28 — the GENERATED .verify.sh's L2 "missing front-matter line"
                         # check compared by substring (`ln not in afront`) instead of exact-line-
                         # set membership, so an append-style edit that kept the original line as a
                         # literal prefix of the new one evaded detection. No new finding code or
                         # exit-code change: patch, not minor — a correctness fix to what the tool
                         # WRITES, same class as 1.1.2.
                         # 1.1.2: BL-27 — the GENERATED .verify.sh had two false-positive triggers
                         # the internal --check/--write assertions do not share: a declared
                         # front-matter regen field (e.g. HANDOFFS.md's receipt count) read as L2
                         # data loss, and a same-commit close-out bundling (this repo's own
                         # established practice) read as an unqualified L1/L3 record alteration.
                         # No new finding code on the TOOL's own CLI and no exit-code change, so:
                         # patch, not minor — this is a correctness fix to what the tool WRITES.
                         # 1.1.0: GRAMMAR_MISMATCH — a grammar this tool cannot read
                         # is no longer reported as an empty file (UAT F1). New finding code and
                         # a new exit status on a distributed tool, so: minor, not patch.

# --- Tunables, all of them judgment, all of them labelled as such in the design ---------------
# THE AGENT READ CAP, RE-DENOMINATED — Phase B, 2026-08-26. The cap is TOKEN-denominated and
# always was. The 2,000-line proxy that stood here was wrong on the axis, and measured across the
# fleet it was STRICTLY DOMINATED: over 18 watched ledgers in 5 repos it fired on 3 and stayed
# silent on 8 that a byte threshold at ANY point in the measured ratio band catches, while
# catching nothing a byte threshold misses. So the axis choice does not rest on picking the right
# constant. It is NOT published as one opaque number — a number goes stale when the harness moves
# and the command does not — but DERIVED from two inputs that each carry their own re-measurement.
READ_CAP_TOKENS = 25_000       # [M] stated verbatim by the tool itself: "exceeds maximum allowed
                               # tokens (25000)". Harness behaviour, not a repo property.
MIN_BYTES_PER_TOKEN = 2.27     # [M] the FLOOR of the band 2.2705–3.0300 B/token measured over 9
                               # real markdown files in 5 repos. The floor and not the mean,
                               # because a guard that must not stay silent on a truncating file
                               # has to assume the densest content it will meet. Deliberately NOT
                               # context_budget.py's `bytes_per_token`: that is calibrated on
                               # OPENING CONTEXT against CLAUDE.md's size, a different quantity —
                               # and re-running its own --calibrate today returns 2.46 at R² 0.59,
                               # a value that predicts FRAMEWORK_LEARNINGS.md truncates when a
                               # probe shows it comes back whole. Re-derive with Appendix A.
READ_CAP_BYTES = int(READ_CAP_TOKENS * MIN_BYTES_PER_TOKEN)   # 56,750 B — computed, never written
READ_REFUSE_BYTES = 256 * 1024 # [M] a SECOND and HARDER boundary, and it is NOT truncation: past
                               # it a default Read is refused outright with ZERO content —
                               # "File content (256.1KB) exceeds maximum allowed size (256KB)".
                               # So "truncation is ordered top-down, and the prefix a session
                               # needs still arrives" is true only BETWEEN the two boundaries.
                               # Past this one nothing arrives at all, front matter included.
                               # 5 of the 18 watched fleet ledgers are already past it.
# --- Phase C2, 2026-08-26: the CLASS A pair, and the budget moved to meet it ------------------
# WHAT CHANGED AND WHY, stated here because both numbers below are judgment and the next session
# must be able to re-open them on the reasoning rather than on taste.
#
# Phase C1 established that the watched population is TWO CLASSES, and that the class this tool
# can act on -- the names in LEDGERS -- is exactly Class A. For those two files READ_CAP_BYTES is
# the wrong thing to FIRE on. It is a true statement about them ("one Read does not deliver this
# whole file") and it stays in the --check report for that reason, but it is not a fault: these
# ledgers are newest-on-top and delivery is an ORDERED PREFIX, so truncation removes the OLDEST
# records, which is the end nothing was reading. Measured across 85 transcripts of this repo, each
# root ledger was read WHOLE exactly ONCE and in PART 1,696 times. What front matter + the newest
# record costs is 30-32% of one read, with ~40 KB of growth headroom (plan §3).
#
# The failure that DOES matter is READ_REFUSE_BYTES, where the prefix stops existing and a default
# Read returns nothing at all -- front matter included. So the Class A arm is denominated against
# the REFUSAL, not against the cap, and it fires BELOW it rather than at it: a trigger set at the
# refusal parks the file exactly on the edge where degradation stops being graceful (plan §3
# caveat 1). 192 KiB leaves 64 KiB of margin under the refusal; 96 KiB is the stop, which is the
# `level with hysteresis` shape ledger-trimmer-design.md §5.2 prescribes for a threshold sitting at
# operating size, and NOT the rate form that was deleted for being unsatisfiable.
#
# ⚠ SCOPED TO THE REPO ROOT, and this was an operator decision made on a measurement. LEDGERS is
# resolved by BASENAME at any depth (`LEDGERS.get(path.name)`, :1674+), so an unscoped relaxation
# would hand the 192 KiB arm to any */CHANGELOG.md or */HANDOFFS.md -- 3.38x READ_CAP_BYTES -- for
# a file the dashboard never classified as anything (its read_cap_class() is a repo-relative PATH
# lookup and answers None for a nested one). A nested ledger keeps READ_CAP_BYTES. See
# Trigger.class_a and evaluate_trigger.
CLASS_A_FIRE_BYTES = 192 * 1024   # 196,608 — fire above this, for a ROOT Class A ledger only
CLASS_A_STOP_BYTES = 96 * 1024    # 98,304 — cut back to at or under this. Deliberately equal to
                                  # int(DEFAULT_BUDGET_BYTES * BYTE_STOP_FRACTION) today, and
                                  # deliberately NOT written as that expression: the two arms
                                  # answer different questions (see the Trigger comment below) and
                                  # deriving one from the other would assert they are one question.
                                  # The coincidence is asserted by a test as INTENTIONAL, so that
                                  # moving one without the other is a decision and not an accident.

# RAISED 64 KiB -> 192 KiB at Phase C2 (option C1), by operator decision, in the SAME change as the
# Class A arm above because separately each is inert: `fires` is `read_fires or byte_fires`, so a
# relaxed read arm changes nothing while a 64 KiB byte arm fires first (plan §5, §10 dragon 1).
# THE OLD JUSTIFICATION IS RETIRED, NOT CARRIED FORWARD. It read "design §5.4: calibrated to the
# three sizes this repo operated at" -- 52,927 / 53,512 / 49,382 B, the post-archive resets of
# 2026-08. Those are no longer the sizes this repo operates at (81,070 and 111,388 B at this
# commit), and the campaign that measured them adjudicated the growth as costing nothing anyone
# reads. A calibration whose basis has moved is not a baseline; it is a stale number with a
# citation. ⚠ A DERIVATION NOTE THE PLAN GOT WRONG AND A SUCCESSOR SHOULD NOT INHERIT: it is
# widely written that this constant is "the number BL-9/BL-32/BL-36/S87/S89 have all measured
# against". That is impossible for BL-9, which CLOSED 2026-08-01 against a constant first written
# 2026-08-03 (df381ea); §5.4's 52,927 B is BL-9's own output commit 7a71df0, so BL-9 is this
# constant's INPUT. The other four were not re-derived and are claimed neither way.
DEFAULT_BUDGET_BYTES = 192 * 1024  # 196,608 — the per-file byte budget, still overridable
                                   # per LedgerSpec and per run via --budget-bytes

# LINE_FIRE_BELOW / LINE_STOP_ABOVE ARE GONE, DELIBERATELY. This note is the record of why, so a
# later session re-adds them on purpose or not at all. They were "archive when headroom falls
# below 15 RECORDS; cut until it is back above 30" — denominated in records of headroom TO the
# cap. Measured at Phase B: a one-read CHANGELOG.md holds 20.9 records and a one-read HANDOFFS.md
# holds 4.3, so a rule demanding 30 records of headroom is UNSATISFIABLE ON BOTH AT EVERY HONEST
# CAP, and `choose_cut` falls through to `return 1` — retaining ONE record with every test in the
# repo still green. It only ever looked satisfiable because 2,000 lines granted CHANGELOG.md 2.32×
# and HANDOFFS.md 8.75× more capacity than a real read. design §5.2 states the reason itself: the
# units-of-headroom form is well-formed only while the cap "sits far above normal operating size",
# and at operating size that design prescribes "a level with hysteresis, not a rate — the form
# that terminates". `byte_fires` + BYTE_STOP_FRACTION below is already that form, so the read cap
# now takes it too. Re-deriving the two thresholds was considered and rejected on the measurement
# rather than on taste; the arithmetic is in read-cap-premise-correction-plan.md, Phase B.
BYTE_STOP_FRACTION = 0.5       # hysteresis — stops a trim re-firing on the next record
SRF_RED = 1.00                 # plan §3.3 H3: at or above this, a reset is the wrong move
ARCHIVE_DIR = "docs/archive"   # layout: ok -- the legacy half of the shard-directory table (LEGACY below)
REBASE_PREFIX = "../../"       # docs/archive/<shard>.md -> repo root is exactly two levels
NEW_DIR = "methodology"        # layout: ok -- the directory a migrated project keeps its framework files in
NEW_ARCHIVE_DIR = NEW_DIR + "/archive"   # the archive moves with the ledgers
TOOL = "methodology_trim.py"   # layout: ok -- this tool's own file name, printed in messages and written into proofs
LEDGER_NAME = "CHANGELOG.md"   # layout: ok -- the action ledger's own file name: the resolver's anchor
RUNNER = "SESSION_RUNNER.md"   # layout: ok -- the framework anchor the resolver reads, named in a refusal
APPARATUS = "FRAMEWORK_APPARATUS.md"   # layout: ok -- a document cited by bare name inside the proof (names are relative to the runner's directory)
SHARD_SUFFIX_MAX = 99          # BL-41 — bound on collision disambiguation; past it, refuse

# === LAYOUT ===
# A ledger sits at its project's root (legacy) or under methodology/ (new). The
# block is the resolver, embedded byte for byte; the canonical suite asserts that. The trimmer uses it
# for ONE question, where the action ledger is, because a trim of any file writes its entry there.

# --- layout resolver: BEGIN ---
import os as _os
from pathlib import Path as _Path


def resolve_layout(root, anchor="SESSION_RUNNER.md"):
    """Return (kind, directory, found): kind is new|legacy|half|none, directory a Path or None,
    found the anchor paths that exist. A half-migrated tree has no directory, by design.
    A file found in both places is the framework's under methodology/ when the runner is under
    methodology/ and not at the root: the root copy is the project's own and is left alone, kind new,
    and found still names both. Any other tie stays half, and the runner cannot decide a tie about itself."""
    root = _Path(root)
    new, old = root / "methodology" / anchor, root / anchor
    found = tuple(p for p in (new, old) if _os.path.isfile(p))
    if len(found) == 2:
        if _os.path.isfile(root / "methodology" / "SESSION_RUNNER.md") and not _os.path.isfile(root / "SESSION_RUNNER.md"):
            return "new", new.parent, found
        return "half", None, found
    if not found:
        return "none", None, ()
    return ("new", new.parent, found) if found[0] == new else ("legacy", root, found)
# --- layout resolver: END ---

# Where a shard goes and how a link is rebased follow the DIRECTORY of the ledger being trimmed:
#   ledger_dir    the directory the ledger's own relative links are written against ('' = the root)
#   archive_dir   where this layout's shards and their proofs are written
#   rebase_prefix the climb from archive_dir back to ledger_dir, applied to every in-domain link
#   parent_links  whether a link target that already starts with ../ is ordinary (it is, one level down)
ShardLayout = collections.namedtuple("ShardLayout", "ledger_dir archive_dir rebase_prefix parent_links")
LEGACY = ShardLayout("", ARCHIVE_DIR, REBASE_PREFIX, False)
NEW = ShardLayout(NEW_DIR, NEW_ARCHIVE_DIR, "../", True)
ARCHIVE_DIRS = (ARCHIVE_DIR, NEW_ARCHIVE_DIR)   # every directory a shard of any layout may sit in


def layout_for(live_rel):
    """The shard layout of the ledger at `live_rel` (repository-relative, posix): new when it sits directly
    in methodology/, legacy for anything else (a root ledger, or a nested one such as starter-kit/)."""
    return NEW if posixpath.dirname(live_rel) == NEW_DIR else LEGACY


def ledger_link(layout, rel):
    """The link target for the repository-relative path `rel` as written INSIDE a ledger of this layout."""
    return posixpath.relpath(rel, layout.ledger_dir) if layout.ledger_dir else rel

# --- "is this plausibly a fresh seed?" — a DIFFERENT question from "is it over its budget" ----
# Deliberately its own literal rather than an alias of DEFAULT_BUDGET_BYTES, and deliberately not
# `opts.budget_bytes`: --budget-bytes tunes when a trim FIRES, and the seeds invite an adopter to
# lower it. Wiring that knob into this test would let a calibration choice decide whether the tool
# tells you your ledger grammar is wrong — and a budget set below 12,124 B would declare the seed
# we ship to be unreadable. The two numbers may drift apart; nothing should couple them.
SEED_PLAUSIBLE_MAX_BYTES = 64 * 1024
SEED_PLAUSIBLE_MAX_LINES = 2000
# ^ THE VALUE IS UNCHANGED AND THE NAME IS NEW, and that is the whole point (Phase B, J3). This
# line count used to be READ_CAP_LINES, borrowed. But the question here is not "does one Read
# deliver this file?" — it is "is a file THIS LONG plausibly a fresh, empty seed, or is my grammar
# wrong?" Nothing about truncation bears on it. Sharing the name meant a correction made for the
# reporter's reasons would silently move the REFUSAL boundary: at a corrected cap, a record-less
# file of 700–2,000 lines would newly refuse with GRAMMAR_MISMATCH instead of reporting NO_RECORDS,
# and no test in this repo would have caught it. The byte disjunct beside it already covers "big
# file"; this one uniquely covers LONG BUT SMALL — say 3,000 lines averaging 20 B. Re-tune it, if
# ever, on seed plausibility and on nothing else.


# =============================================================================================
# Findings — the tool's output vocabulary.
#
# Tests assert on CODES, never on the process exit code: the exit code is a union over every
# check the tool runs, so adding one check silently re-labels unrelated assertions (design §6.3).
# =============================================================================================

class Finding:
    __slots__ = ("code", "message")

    def __init__(self, code, message):
        self.code = code
        self.message = message

    def __repr__(self):
        return "Finding(%s)" % self.code


class Result:
    """Everything one --file evaluation produced. `codes` is the assertable surface."""

    def __init__(self, path):
        self.path = path
        self.findings = []
        self.exit = 0
        self.plan = None          # TrimPlan, when one was computed
        self.written = []         # paths actually written

    def add(self, code, message, exit_code=None):
        self.findings.append(Finding(code, message))
        if exit_code is not None and exit_code > self.exit:
            self.exit = exit_code
        return self

    @property
    def codes(self):
        return [f.code for f in self.findings]

    def has(self, code):
        return code in self.codes


# =============================================================================================
# Config table — a table in the tool, never a config file.
#
# A file with no entry exits 3. It does NOT fall back to a generic rule, because a generic rule
# is exactly what would mis-zone an adopter's differently-shaped ledger (design §6.3).
# =============================================================================================

class LedgerSpec:
    def __init__(self, basename, record_kind, footer_mode, date_of_record,
                 record_start=None, fence_info=None, regenerated=(), budget_bytes=DEFAULT_BUDGET_BYTES,
                 content_probe=None, seed_negation=None, stub_marker=None):
        self.basename = basename
        self.record_kind = record_kind        # "heading" | "fence"
        self.record_start = record_start      # compiled regex, for record_kind == "heading"
        self.fence_info = fence_info          # info string, for record_kind == "fence"
        self.footer_mode = footer_mode        # "separator" | "none"
        self.date_of_record = date_of_record  # callable(record_text) -> "YYYY-MM-DD" or None
        self.regenerated = list(regenerated)  # [(name, compiled regex w/ 3 groups, value_fn)]
        self.budget_bytes = budget_bytes
        self.content_probe = content_probe    # loose "this LOOKS like a record" regex, or None
        self.seed_negation = seed_negation    # the seed comment's own "and there are no X below"
        # What a PENDING STUB looks like (compiled with re.M, matched against one record's text), or
        # None. A stub is a record a session commits at its claim and OVERWRITES IN PLACE at
        # close-out. Declare one only for a ledger whose records are finalized by editing: a
        # ledger that never edits a committed record has no stub in this sense, and a marker there
        # would label a final record "pending" (see the HANDOFFS.md and CHANGELOG.md entries below).
        # It travels in the generated proof as STUB_PATTERN, so a frozen script can still use it.
        self.stub_marker = stub_marker


def _changelog_date(text):
    m = re.match(r"^### (\d{4}-\d{2}-\d{2}) · ", text)
    return m.group(1) if m else None


def _handoff_date(text):
    m = re.search(r"^date: (\d{4}-\d{2}-\d{2})\s*$", text, re.M)
    return m.group(1) if m else None


LEDGERS = {
    "CHANGELOG.md": LedgerSpec(   # layout: ok -- a ledger's own file name, matched at any depth by basename
        basename="CHANGELOG.md",   # layout: ok -- the same name, the spec's key
        record_kind="heading",
        # Anchored on the dated, source-tagged heading the ledger's own audit grep uses.
        record_start=re.compile(r"^### \d{4}-\d{2}-\d{2} · \["),
        footer_mode="separator",
        date_of_record=_changelog_date,
        # The live root ledger carries no count sentence today, so this list is empty and the
        # pointer block below is the whole of the front-matter change. Declared-empty is not the
        # same as unchecked: L2 still confines the front-matter diff to the pointer block.
        regenerated=(),
        # Evidence that entries EXIST in a grammar this config cannot read. Anchored to a line
        # that could plausibly BE a record — an ATX heading or a table row — not to "a date
        # somewhere on the line", which also matches ordinary front-matter prose describing dates.
        # Measured over the real population: the anchored form loses no detection — 147 and 87 hits
        # on the two ledgers the UAT named, and 11 and 4 on two more found while building this fix
        # and NOT part of that audit — while dropping to zero on both shipped seeds and on dated
        # prose. Do not re-attribute all four to the UAT; it examined six repositories, not eight.
        content_probe=re.compile(r"^(#{1,6} |\|).*\d{4}-\d{2}-\d{2}"),
        # No separate negation: for a HEADING-keyed ledger the probe already subsumes it. Every
        # `### <date>` line is also `#{1,6} `-shaped and dated, so a negation here can never be the
        # only signal that fires, and a clause no mutant can falsify is a comment shaped like a
        # guard. HANDOFFS.md keeps one because its records are fences, where that is not true.
        seed_negation=None,
    ),
    "HANDOFFS.md": LedgerSpec(   # layout: ok -- a ledger's own file name, matched at any depth by basename
        basename="HANDOFFS.md",   # layout: ok -- the same name, the spec's key
        record_kind="fence",
        fence_info="handoff",
        # Declared to have NO footer: trailing prose below the last fence belongs to that receipt.
        # The declaration is asserted, not assumed — see classify_zones().
        footer_mode="none",
        date_of_record=_handoff_date,
        regenerated=(
            ("retained receipt count",
             re.compile(r"(This file currently holds \*\*)(\d+)(\*\*)"),
             lambda ctx: str(ctx["retained"])),
        ),
        # The SAME probe as CHANGELOG.md, deliberately. The first draft left this None on the
        # argument that a receipt ledger keeps its records inside fences — true of a WORKING one,
        # and beside the point for a broken one: a ledger whose receipts are not ```handoff fences
        # keeps them somewhere, and heading-shaped is the likeliest somewhere. Leaving it None also
        # made the tool's strictness depend on which of two filenames you were holding, which is a
        # guard you can walk around by picking a name. Measured at zero hits on the shipped seed
        # (its worked receipt is inside a 4-backtick wrapper, and the probe is fence-aware).
        content_probe=re.compile(r"^(#{1,6} |\|).*\d{4}-\d{2}-\d{2}"),
        # This file's seed states its own freshness rule in its own terms — fresh "While this line
        # is present AND there are no `session:` blocks below" — so the negation is `session:`,
        # not a dated heading. Fence-aware, so the seed's wrapped example does not count itself.
        seed_negation=re.compile(r"^session:\s"),
        # Phase 1B commits this ledger's record 0 as `status: pending` and Phase 3D overwrites it to
        # `status: complete` IN PLACE, so a pending record 0 is a stub by the runner's own design.
        # One whole line (`status:` is a single-line key), so a receipt that merely QUOTES the
        # marker mid-line in a long field is not one -- and that line must sit INSIDE the receipt's
        # own fence, the ```handoff block that opens the record: a complete receipt with the same
        # line in its commentary, or in a second fenced block, is not a stub. (The first version
        # searched the whole record, so a real loss from such a receipt was labelled a recognised
        # stub finalize at exit 4.) The opening run of backticks or tildes is captured, and a line
        # that starts with it closes the fence; a lazy line-by-line scan, linear in the record.
        # CHANGELOG.md declares none, deliberately: its
        # lifecycle is "a committed entry is never edited" and a claim's `(in progress)` entry
        # stays as written when close-out adds its own (FRAMEWORK_APPARATUS.md, The Action
        # Ledger), so such an entry is a FINAL record: every claim in this repo's own ledger still
        # reads (in progress).
        stub_marker=re.compile(
            r"\A(`{3,}|~{3,})handoff[^\n]*\n(?:(?!\1)[^\n]*\n)*?status: pending[ \t\r]*$", re.M),
    ),
}


# =============================================================================================
# Fence tracking — mandatory, and the seed files are the proof.
#
# A `CHANGELOG.md` seeded before ledger-format 2 holds 3 `^### YYYY-MM-DD` lines and ALL 3 are
# inside fenced documentation examples — every adopter seeded that early still carries them,
# though the current seed points at FRAMEWORK_APPARATUS.md §The Action Ledger instead;
# `starter-kit/HANDOFFS.md` holds 1 ```handoff and it is inside a 4-backtick wrapper. A trimmer
# that is not fence-aware trims an adopter's freshly seeded ledger on day one (design §2.2).
# =============================================================================================

_FENCE = re.compile(r"^(`{3,}|~{3,})(.*)$")


def fence_scan(lines):
    """Yield (index, stripped_line, inside_before, info_string).

    `inside_before` is the fence state BEFORE this line, so a fence-opening line reports False —
    which is what makes a ```handoff opener recognisable as a record start.
    """
    marker = None
    for i, raw in enumerate(lines):
        s = raw.rstrip("\r\n")
        inside_before = marker is not None
        m = _FENCE.match(s)
        info = ""
        if marker is None:
            if m:
                marker = (m.group(1)[0], len(m.group(1)))
                info = m.group(2).strip()
        else:
            ch, n = marker
            if m and m.group(1)[0] == ch and len(m.group(1)) >= n and m.group(2).strip() == "":
                marker = None
        yield i, s, inside_before, info


def code_span_ranges(line):
    """Character ranges covered by inline code spans, so a link inside one is out of domain.

    Not hypothetical: the 2026-08-01 shard contains `](../../` inside an inline code span, in a
    sentence explaining the rebase. A naive key rewrites the explanation of the rewrite.
    """
    ranges = []
    i = 0
    n = len(line)
    while i < n:
        if line[i] == "`":
            j = i
            while j < n and line[j] == "`":
                j += 1
            ticks = j - i
            k = j
            while k < n:
                if line[k] == "`":
                    m = k
                    while m < n and line[m] == "`":
                        m += 1
                    if m - k == ticks:
                        ranges.append((i, m))
                        i = m
                        break
                    k = m
                else:
                    k += 1
            else:
                break
            continue
        i += 1
    return ranges


# =============================================================================================
# Zone classification — declared, never inferred. Ambiguity is a refusal.
# =============================================================================================

class Zones:
    def __init__(self, lines, starts, footer_start):
        self.lines = lines
        self.starts = starts                  # record start line indices
        self.footer_start = footer_start      # index, or len(lines) when there is no footer
        self.front_end = starts[0] if starts else footer_start

    @property
    def front(self):
        return "".join(self.lines[:self.front_end])

    @property
    def footer(self):
        return "".join(self.lines[self.footer_start:])

    def record_spans(self):
        """[(start, end)] — a record runs to the next record start, or to the footer.

        Design §2.2 defines both families this way: a record ends at "the line before the next
        record start / footer". Inter-record scaffolding (`## YYYY-MM` group headings, `---`
        separators) therefore rides inside the preceding record's span and moves with it. That is
        a partition; regenerating those headings in both files would be duplication, which L3
        forbids by construction.
        """
        spans = []
        for k, s in enumerate(self.starts):
            e = self.starts[k + 1] if k + 1 < len(self.starts) else self.footer_start
            spans.append((s, e))
        return spans

    def records(self):
        return ["".join(self.lines[s:e]) for s, e in self.record_spans()]


def classify_zones(text, spec, result):
    """Split into FRONT MATTER | RECORDS | FOOTER. Returns Zones, or None after a refusal."""
    lines = text.splitlines(keepends=True)
    starts, hrs = [], []
    for i, s, inside, info in fence_scan(lines):
        if inside:
            continue
        if spec.record_kind == "heading" and spec.record_start.match(s):
            starts.append(i)
        elif spec.record_kind == "fence" and info == spec.fence_info:
            starts.append(i)
        if s.strip() == "---":
            hrs.append(i)

    if not starts:
        return Zones(lines, [], len(lines))

    last = starts[-1]
    tail_hrs = [i for i in hrs if i > last]

    if spec.footer_mode == "separator":
        # A footer is a standalone `---` after the last record start whose remainder contains no
        # further record start. In a newest-on-top file this sits exactly where an oldest-first
        # cut takes from, which is how the scope footer migrated into the shard.
        for i in tail_hrs:
            if "".join(lines[i + 1:]).strip():
                return Zones(lines, starts, i)
        return Zones(lines, starts, len(lines))

    if spec.footer_mode == "none":
        # Declared to have no footer — and the declaration is ASSERTED. Trailing content set apart
        # by a separator is content the config cannot name, so the run aborts with the span printed
        # rather than sweeping it into a record that is about to move.
        for i in tail_hrs:
            span = "".join(lines[i + 1:])
            if span.strip():
                result.add(
                    "ZONE_UNCLASSIFIED",
                    "%s declares footer_mode='none', but line %d is a standalone '---' with %d B of "
                    "content after it that the config cannot classify. Refusing rather than guessing "
                    "which zone it belongs to. Span:\n%s"
                    % (spec.basename, i + 1, len(span.encode("utf-8")), _indent(span[:400])),
                    exit_code=2,
                )
                return None
        return Zones(lines, starts, len(lines))

    result.add("NO_CONFIG", "unknown footer_mode %r for %s" % (spec.footer_mode, spec.basename), exit_code=3)
    return None


def _safe_cut_key(key):
    """A cut key must be a flat filename fragment — no separator, no leading dot."""
    return bool(re.match(r"^[A-Za-z0-9][A-Za-z0-9._-]*$", key or ""))


def shard_name_taken(shard_path):
    """True if EITHER half of the pair this name would write already exists.

    A trim writes `<shard>.md` and `<shard>.md.verify.sh` together. An interrupted or partially
    reverted run can leave the proof behind without its shard, and a check that looked only at the
    shard would then report the name free and overwrite a frozen proof — the same corruption the
    write-once rule exists to exclude, one file over. The pair is the unit, so the pair is the test.
    """
    return shard_path.exists() or Path(str(shard_path) + ".verify.sh").exists()


def shard_name_taken_anywhere(repo, name):
    """True if a shard of this NAME exists in any archive directory. A project that moved its ledger
    still holds the shards its legacy trims wrote under docs/archive/ (the archive moves last), and
    "-through-<date>" is a span label, so a name is never reused across the two."""
    return any(shard_name_taken(repo / d / name) for d in ARCHIVE_DIRS)


def _indent(s, pad="    | "):
    return "\n".join(pad + ln for ln in s.splitlines())


# =============================================================================================
# The only permitted mutation: a uniform ../../ prefix on root-relative link targets.
#
# The domain predicate IS the contract. `](` alone is not it: on the corpus the design cites, of
# 23 link targets in the 2026-08-01 shard exactly ONE is a genuine candidate and 14 are absolute
# URLs the bare key would have rewritten into `](../../https://…)`.
# =============================================================================================

_LINK = re.compile(r"\]\(([^)\s]*)\)")
_SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.\-]*:")


def _in_domain(target, parent_links=False):
    if not target:
        return False
    if _SCHEME.match(target):          # absolute URL / mailto:
        return False
    if target.startswith("#"):         # in-page anchor
        return False
    if target.startswith("/"):         # absolute path
        return False
    if target.startswith("../") and not parent_links:   # already relative — prefixing it is not invertible
        return False                                     # (in the new layout it is: the prefix is one ../)
    return True


def _map_links(text, fn):
    """Apply fn to every in-domain link target outside fenced blocks and inline code spans."""
    lines = text.splitlines(keepends=True)
    out = []
    for i, s, inside, info in fence_scan(lines):
        raw = lines[i]
        if inside or _FENCE.match(s):
            out.append(raw)
            continue
        spans = code_span_ranges(raw)

        def repl(m):
            if any(a <= m.start() < b for a, b in spans):
                return m.group(0)
            new = fn(m.group(1))
            return m.group(0) if new is None else "](%s)" % new

        out.append(_LINK.sub(repl, raw))
    return "".join(out)


def transform_record(text, layout=LEGACY):
    return _map_links(text, lambda t: layout.rebase_prefix + t if _in_domain(t, layout.parent_links) else None)


def invert_record(text, layout=LEGACY):
    def back(t):
        if not t.startswith(layout.rebase_prefix):
            return None
        stripped = t[len(layout.rebase_prefix):]
        return stripped if _in_domain(stripped, layout.parent_links) else None
    return _map_links(text, back)


def check_invertible(records, result, layout=LEGACY):
    """Apply the transform then its inverse and assert the round-trip is the identity.

    "Uniform because uniform is invertible and therefore provable" — operationally, this. A record
    that already carries a `../`-prefixed target cannot survive the round-trip, so it is rejected
    rather than silently mangled.
    """
    bad = []
    for idx, rec in enumerate(records):
        if invert_record(transform_record(rec, layout), layout) != rec:
            bad.append(idx)
    if bad:
        result.add(
            "TRANSFORM_NOT_INVERTIBLE",
            "the %s rebase does not round-trip to the identity on record(s) %s — refusing. A "
            "record carrying an already-relative ('../') link target cannot be rebased provably."
            % (layout.rebase_prefix, ", ".join(str(b) for b in bad)),
            exit_code=2,
        )
        return False
    return True


# =============================================================================================
# The three assertions. Pure functions over the in-memory partition, so a test can drive each
# one RED with a corrupted triple and watch it fail before any green is trusted.
# =============================================================================================

def assert_L1(before_records, retained_records, shard_records, result, layout=LEGACY):
    """records(live_after) ++ invert(transform(records(shard))) == records(live_before).

    Scoped to the RECORDS zone. The unscoped whole-file form is unsatisfiable on any run that
    regenerates the pointer, and does not hold on the real event either (design §4.2).

    NOTE — THE OPERAND ORDER IS THE REVERSE OF THE DESIGN'S §4.2 FORMULA, AND THE DESIGN IS WRONG.
    §4.2 writes `invert(transform(records(shard))) ++ records(live_after)`, which holds only for an
    OLDEST-on-top ledger. Both ledgers here are NEWEST-on-top — the shard takes the oldest records,
    from the BOTTOM — so the retained (newer) records precede the archived (older) ones. The
    design's order fails on the very first real run, at char 26 of a reconstruction with the correct
    total length: not loss, just the two halves swapped. Found by implementing it; recorded in the
    S37 close-out rather than silently corrected.
    """
    reconstructed = "".join(retained_records) + "".join(invert_record(r, layout) for r in shard_records)
    original = "".join(before_records)
    if reconstructed != original:
        i = _first_diff(reconstructed, original)
        result.add(
            "L1_MISMATCH",
            "records-zone concatenation is not byte-identical to the pre-trim records zone: first "
            "difference at char %d (reconstructed %d B, original %d B)."
            % (i, len(reconstructed.encode("utf-8")), len(original.encode("utf-8"))),
            exit_code=2,
        )
        return False
    return True


def assert_L2(before_zones, after_front, after_footer, shard_text, declared_inserts, reversals,
              result, layout=LEGACY):
    """Zone pinning — every FOOTER byte stays live and is absent from the shard; the FRONT MATTER
    diff is confined to the declared regenerated fields and the pointer block.

    This is the assertion whose absence cost a paragraph.
    """
    ok = True
    footer = before_zones.footer

    if footer.strip():
        if after_footer != footer:
            result.add(
                "L2_FOOTER_ALTERED",
                "the FOOTER zone (%d B) is not byte-identical in the live file after the trim. The "
                "footer is file-scoped, not a record; it is pinned to live, always."
                % len(footer.encode("utf-8")),
                exit_code=2,
            )
            ok = False
        # Compare against the INVERTED shard. A footer swept into the records zone travels through
        # the ../../ rebase on its way in, so its link targets are rewritten and a verbatim
        # substring test misses it — including on the real 020ba3f footer, whose one link is
        # exactly the kind the transform rewrites.
        if footer.strip() and (footer.strip() in shard_text
                               or footer.strip() in invert_record(shard_text, layout)):
            result.add(
                "L2_FOOTER_MOVED",
                "the FOOTER zone appears in the shard. In a newest-on-top file the footer sits "
                "exactly where an oldest-first cut takes from, so it migrates BY POSITION unless "
                "something pins it — this is the `020ba3f` loss, caught.",
                exit_code=2,
            )
            ok = False

    # The front-matter diff must be CONFINED to the declared changes — itself an assertion, not a
    # carve-out. Proved by REVERSING each declared change and requiring the original bytes back:
    # remove the pointer block, then put every regenerated field's old value back. Anything else
    # that moved survives the reversal and shows up as a mismatch.
    #
    # The exception is load-bearing and was first written as a contradiction — the zone model says
    # front matter is rewritten (counts and pointers change every run), while a flat "byte-identical"
    # L2 forbids exactly that. Naming the regenerated fields is what makes both true at once, and it
    # converts the rewrite from an unconstrained edit into a bounded one.
    residue = after_front
    for n, block in enumerate(declared_inserts):
        if not block:
            continue          # an optional declared insertion this run did not make
        if block in residue:
            residue = residue.replace(block, "", 1)
        elif n == 0:
            result.add("L2_POINTER_MISSING",
                       "the shard pointer block is not present verbatim in the rewritten front "
                       "matter; a severed record set with no pointer to its shard is the failure "
                       "mode that ruled out truncate-and-let-git-be-the-archive.", exit_code=2)
            ok = False
        else:
            result.add("L2_DECLARED_INSERT_MISSING",
                       "a declared front-matter insertion is not present verbatim: %r" % block[:60],
                       exit_code=2)
            ok = False
    for rx, old, new in reversals:
        m = rx.search(residue)
        if m and m.group(2) == new:
            residue = residue[:m.start()] + m.group(1) + old + m.group(3) + residue[m.end():]
    if residue != before_zones.front:
        i = _first_diff(residue, before_zones.front)
        result.add(
            "L2_FRONTMATTER_UNDECLARED",
            "the FRONT MATTER changed outside the declared regenerated fields and the pointer "
            "block: reversing every declared change does not restore the original bytes (first "
            "residual difference at char %d). Front matter may be rewritten only where the config "
            "says it may be." % i,
            exit_code=2,
        )
        ok = False
    return ok


def assert_L3(before_records, retained_records, shard_source_records, result):
    """Record partition by identity, ORDER and byte-equality of each record.

    Not hypothetical: the first manual archive moved 19 receipts and rewrote the RETAINED S22
    receipt in the same commit (1,791 -> 1,799 chars). The correction was right; bundling it into
    the move made "the move was verbatim" unfalsifiable. A run is a pure partition, or it aborts.
    """
    rebuilt = list(retained_records) + list(shard_source_records)
    if len(rebuilt) != len(before_records):
        result.add(
            "L3_RECORD_COUNT",
            "record partition is not a partition: %d before, %d after (retained %d + archived %d)."
            % (len(before_records), len(rebuilt), len(retained_records), len(shard_source_records)),
            exit_code=2,
        )
        return False
    altered = [i for i, (a, b) in enumerate(zip(before_records, rebuilt)) if a != b]
    if altered:
        i = altered[0]
        result.add(
            "L3_RECORD_ALTERED",
            "record %d is not byte-identical across the move (%d B before, %d B after). A trim is a "
            "pure move; an edit co-mingled with it makes losslessness unfalsifiable. Altered "
            "record(s): %s" % (i, len(before_records[i].encode("utf-8")),
                               len(rebuilt[i].encode("utf-8")),
                               ", ".join(str(x) for x in altered)),
            exit_code=2,
        )
        return False
    return True


def _first_diff(a, b):
    n = min(len(a), len(b))
    for i in range(n):
        if a[i] != b[i]:
            return i
    return n


# =============================================================================================
# git helpers
# =============================================================================================

def git(repo, *args):
    try:
        p = subprocess.run(["git", "-C", str(repo)] + list(args),
                           capture_output=True, text=True, check=False)
    except OSError:
        return None
    return p.stdout.rstrip("\n") if p.returncode == 0 else None


def git_bytes(repo, *args):
    try:
        p = subprocess.run(["git", "-C", str(repo)] + list(args),
                           capture_output=True, check=False)
    except OSError:
        return None
    return p.stdout if p.returncode == 0 else None


def repo_root(path):
    r = git(path.parent if path.is_file() else path, "rev-parse", "--show-toplevel")
    return Path(r) if r else None


def size_at(repo, sha, relpath):
    b = git_bytes(repo, "show", "%s:%s" % (sha, relpath))
    return None if b is None else len(b)


def lines_at(repo, sha, relpath):
    b = git_bytes(repo, "show", "%s:%s" % (sha, relpath))
    return None if b is None else b.decode("utf-8", "replace").count("\n")


# =============================================================================================
# The trigger — two metrics, because there are two distinct failure modes. BOTH ARE NOW LEVELS
# WITH HYSTERESIS on the same axis (bytes), and that is the Phase B change: what used to be a
# line-denominated RATE is now a byte-denominated LEVEL.
#
#   READ DELIVERY — does one `Read` still return this file? The cap is TOKEN-denominated
#   (~25,000), truncation is ANNOUNCED rather than silent, and there is a SECOND boundary at
#   256 KiB past which a default read is REFUSED with zero content. READ_CAP_BYTES converts the
#   token cap at the densest content measured, so the guard is conservative by construction.
#   Re-measure with Appendix A of docs/planning/read-cap-premise-correction-plan.md; nothing in
#   this repo can falsify it, because nothing here can invoke the agent's Read tool.
#
#   AND THE METRIC MEASURES A CONDITION IT MAY NOT REMEDY (BL-52, open, and Phase B did not close
#   it). Truncation is ordered top-down and these ledgers are newest-on-top, so between the two
#   boundaries the records a cut removes are ones a whole-file read was NOT DELIVERING ANYWAY:
#   the delivered prefix is the same before and after, and what changes is that the reader stops
#   being WARNED. Two things narrow that caveat rather than dissolve it. Past READ_REFUSE_BYTES
#   there IS no delivered prefix, so a cut back under it turns nothing into something. And below
#   the cap the whole file is delivered and every byte is paid for, so a cut moves a file from
#   truncated to fully delivered. The caveat bites hardest well past the cap and not at all near
#   it. Do not read this metric as a settled argument for cutting; do not read it as no argument.
#
#   CONTEXT TAX — G1, the operator's stated goal. Bytes, against a per-file budget. A separate
#   claim, not covered by the caveat above, and untouched by Phase B.
#
# The two are deliberately NOT deduplicated here even though they now share an axis: they answer
# different questions and their thresholds have unrelated provenance. Whether the dashboard should
# still report them as two rows is S38's residual 1, still open (Phase C).
class Trigger:
    def __init__(self):
        self.size_bytes = 0
        self.budget = DEFAULT_BUDGET_BYTES
        # PHASE C2. False is the CONSERVATIVE default and that is deliberate: a caller that never
        # sets it gets the tighter READ_CAP_BYTES arm, so forgetting to classify errs toward
        # firing early rather than toward silence. evaluate_trigger sets it from the file's
        # repo-relative path -- never from its basename, which is the distinction the scoping
        # decision turns on.
        self.class_a = False
        self.srf = None                # (value, boundary_sha) for the most recent archive
        self.srf_largest = None        # (value, boundary_sha) for H3's own largest-drop boundary
        self.srf_abstains = None

    @property
    def read_fire_at(self):
        """The read arm's threshold for THIS file. One place, so fire and stop cannot diverge.

        A root Class A ledger is denominated against the REFUSAL (CLASS_A_FIRE_BYTES); everything
        else keeps the one-read cap. The two are not degrees of the same thing: below the refusal
        a Class A read still delivers front matter and the newest records, and past it no read
        delivers anything."""
        return CLASS_A_FIRE_BYTES if self.class_a else READ_CAP_BYTES

    @property
    def read_stop_at(self):
        """The read arm's STOP for this file — the half `stops()` reads.

        SEPARATE FROM read_fire_at ON PURPOSE, and this is the trap Phase C2 was written to avoid.
        Before C2 the fire and the stop were the SAME constant (READ_CAP_BYTES), so moving "the
        read arm's threshold" read like one edit. It is two. Moving only the fire leaves
        `choose_cut` still cutting back to 56,750 B -- silently, with every test green, because
        nothing asserted what a trim cuts BACK to. Both are named here so a future move of one is
        visibly a move of one."""
        return CLASS_A_STOP_BYTES if self.class_a else READ_CAP_BYTES

    @property
    def read_fires(self):
        return self.size_bytes > self.read_fire_at

    @property
    def byte_fires(self):
        return self.size_bytes > self.budget

    @property
    def fires(self):
        return self.read_fires or self.byte_fires

    def stops(self, size_bytes, unused_line_count=None, unused_de=None, unused_dl=None):
        """Both stop conditions must hold. Fire if EITHER fires; stop only when BOTH stop.

        Both are LEVELS now, so both terminate — which is the property the deleted line rate did
        not have. `read_ok` is written out rather than left implicit because `--budget-bytes` is an
        adopter-facing knob and a raised budget must not quietly let a file stop above the read
        arm's stop.

        ⚠ WHICH ARM BINDS MOVED AT PHASE C2, and the direction is worth stating. At the old budget
        `byte_ok` was the tighter of the two (32,768 B against READ_CAP_BYTES' 56,750). At the
        raised budget the two COINCIDE for a root Class A ledger — 98,304 B on both sides — and for
        everything else `read_ok` (56,750) is now the tighter. So a nested ledger, or any file
        whose class was not established, still stops at the one-read cap no matter what the budget
        says. That is the conservative direction, and it is the reason `class_a` defaults False.

        When this returns False at EVERY retained count, `choose_cut` still falls through to
        `return 1` — but that now means what it says: trimming genuinely cannot satisfy the goal,
        e.g. the front matter alone is over. It is no longer reachable by a rule that was
        unsatisfiable by construction, which is what the line rate had become."""
        byte_ok = size_bytes <= int(self.budget * BYTE_STOP_FRACTION)
        read_ok = size_bytes <= self.read_stop_at
        return byte_ok and read_ok


def archive_events(repo, spec, layout=LEGACY):
    """[(sha, pre_size, post_size, relpath)] for every shard of this ledger, oldest first.

    Derived by GLOB over the archive directory, never from hardcoded literal paths: `bin/tests.sh`
    wires exactly one shard by literal path in two places, so a second shard would never be checked
    and the suite would still pass (design §8.2). A ledger under methodology/ reads BOTH directories:
    the shards its legacy trims wrote are its history, since the archive moves last.
    """
    stem = spec.basename[:-3] if spec.basename.endswith(".md") else spec.basename
    dirs = [layout.archive_dir] + [d for d in ARCHIVE_DIRS if d != layout.archive_dir and layout == NEW]
    events = []
    for d in dirs:
        adir = repo / d
        if not adir.is_dir():
            continue
        for shard in sorted(adir.glob("%s-*.md" % stem)):
            rel = shard.relative_to(repo).as_posix()
            sha = git(repo, "log", "--diff-filter=A", "-1", "--format=%H", "--", rel)
            if not sha:
                continue
            # The ledger sat where THIS shard's own layout puts it when the shard was written: a shard in
            # the legacy directory was trimmed from a root ledger, even if the ledger has moved since.
            ledger_path = posixpath.join(NEW_DIR, spec.basename) if d == NEW_ARCHIVE_DIR else spec.basename
            pre = size_at(repo, sha + "^", ledger_path)
            post = size_at(repo, sha, ledger_path)
            if pre is None or post is None or pre <= post:
                continue
            events.append((sha, pre, post, rel))
    # Order by position in the commit graph, NEWEST first, then reverse — never by %ct. Two
    # archives committed in the same second are ordinary (a script, a test), and a timestamp tie
    # falls back to sha order, which is arbitrary: "the most recent archive" would then be a coin
    # flip, and the SRF refusal is decided by exactly that choice.
    #
    # MUTATION NOTE, recorded rather than papered over: replacing this with a plain `events.sort()`
    # (i.e. sha order) SURVIVES the test suite. It is not an equivalent mutant — sha order is wrong
    # in general — but for a two-event fixture sha order coincides with graph order about half the
    # time, and commit shas vary run to run, so no functional test can kill it deterministically.
    # Claiming it as covered would be the inflated-mutation-score failure this repo already names.
    walk = git(repo, "rev-list", "--topo-order", "HEAD") or ""
    rank = {sha: i for i, sha in enumerate(walk.split())}
    events.sort(key=lambda e: -rank.get(e[0], 1 << 30))
    return events


def is_root_class_a(repo, path, spec):
    """Is this file a Class A ledger AT THE REPOSITORY ROOT, or directly under methodology/?

    PHASE C2, and the whole point is that this asks a different question from `LEDGERS.get(name)`.
    That lookup is by BASENAME at any depth, so `starter-kit/CHANGELOG.md` and a hypothetical
    `docs/x/HANDOFFS.md` both resolve to a spec and get a fully evaluated trigger. Having a
    grammar is what makes a file TRIMMABLE; sitting at the root is what makes it the ledger the
    protocol actually reads, and only the latter earns the relaxed Class A arm.

    This mirrors methodology_dashboard.py's read_cap_class(), which is a repo-relative PATH lookup
    and answers None -- neither A nor B -- for a nested one. The two tools were already asking
    different questions here; before C2 the difference cost nothing because both arms used the
    same constant. Returns False on anything it cannot resolve, which routes the caller to the
    tighter arm.

    A ledger a project moved under methodology/ is the same ledger at its new address, the
    one the protocol reads, so it earns the same arm. `starter-kit/CHANGELOG.md` and a ledger nested
    anywhere else still do not."""
    try:
        rel = path.resolve().relative_to(repo).as_posix()
    except (ValueError, OSError):
        return False
    return rel in (spec.basename, posixpath.join(NEW_DIR, spec.basename))


def evaluate_trigger(repo, path, spec, zones, budget, result):
    t = Trigger()
    t.budget = budget
    t.class_a = is_root_class_a(repo, path, spec)
    text = read_text(path)
    t.size_bytes = len(text.encode("utf-8"))

    events = archive_events(repo, spec, layout_for(posixpath.relpath(str(path.resolve()), str(repo))))

    # --- SRF: reported for BOTH boundaries, because they differ by 3x on the same file ---------
    if not events:
        t.srf_abstains = ("no prior archive — SRF is undefined before a ledger's first archive "
                          "(H3's own stated limit). Abstaining rather than computing a zero.")
    else:
        def srf(pre, post):
            return None if pre == post else (t.size_bytes - post) / float(pre - post)
        recent = events[-1]
        t.srf = (srf(recent[1], recent[2]), recent[0])
        largest = max(events, key=lambda e: e[1] - e[2])
        t.srf_largest = (srf(largest[1], largest[2]), largest[0])

    result.plan_trigger = t
    return t


# =============================================================================================
# The plan
# =============================================================================================

class TrimPlan:
    def __init__(self):
        self.retained = []
        self.archived = []
        self.shard_rel = None
        self.verify_rel = None
        self.cut_key = None
        self.span = None
        self.before_bytes = 0
        self.after_bytes = 0
        self.live_after = None
        self.shard_text = None
        self.verify_text = None
        self.ledger_entry = None
        self.pointer_block = None


def choose_cut(zones, spec, trigger, explicit, spec_date, result):
    """Pick how many records to retain. Cuts are by POSITION in file order, never by sorting on a
    parsed key: this ledger interleaves two independent S<N> sequences that collide, and a calendar
    day straddles the existing cut (design §2.3)."""
    records = zones.records()
    n = len(records)
    front_b = len(zones.front.encode("utf-8"))
    foot_b = len(zones.footer.encode("utf-8"))
    front_l = zones.front.count("\n")
    foot_l = zones.footer.count("\n")

    def resulting(k):
        keep = records[:k]
        b = front_b + foot_b + sum(len(r.encode("utf-8")) for r in keep)
        l = front_l + foot_l + sum(r.count("\n") for r in keep)
        return b, l

    if explicit is not None:
        k = _explicit_retain(records, spec, explicit, spec_date, result)
        if k is None:
            return None
        return k

    for k in range(n - 1, 0, -1):
        b, l = resulting(k)
        if trigger.stops(b):
            return k
    return 1


def _explicit_retain(records, spec, explicit, repo, result):
    if explicit.isdigit():
        k = int(explicit)
        if not (0 < k < len(records)):
            result.add("CUT_OUT_OF_RANGE",
                       "--cut %s must retain between 1 and %d records" % (explicit, len(records) - 1),
                       exit_code=3)
            return None
        return k
    date = explicit
    if explicit.startswith("@"):
        iso = git(repo, "log", "-1", "--format=%cs", explicit[1:])
        if not iso:
            result.add("CUT_UNKNOWN_REF", "--cut %s: no such git ref" % explicit, exit_code=3)
            return None
        date = iso
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", date):
        result.add("CUT_BAD_KEY", "--cut %s is neither a count, a YYYY-MM-DD date, nor @<ref>"
                   % explicit, exit_code=3)
        return None
    # Archive every record dated <= date; records are newest-on-top, so retain the prefix.
    k = 0
    for rec in records:
        d = spec.date_of_record(rec)
        if d is not None and d <= date:
            break
        k += 1
    if k == 0 or k >= len(records):
        result.add("CUT_OUT_OF_RANGE",
                   "--cut %s selects %d retained records of %d — refusing" % (explicit, k, len(records)),
                   exit_code=3)
        return None
    return k


# =============================================================================================
# What the trimmer writes
# =============================================================================================

def assemble_live(front, retained, footer):
    """Rebuild the live file from its three zones.

    A named step rather than an inline concatenation, so a test can replace it and prove that L2
    is wired to the ARTIFACT: with `assert_L2` handed the before-footer as its after-footer (the
    defect this file shipped once), a footer-dropping assembly is written with [L2_OK].
    """
    return front + "".join(retained) + footer


def build_pointer_block(spec, shard_rel, verify_rel, count, span, live_rel, layout=None):
    """The block a trim writes into the live ledger's front matter. The displayed path is repository-rooted;
    the link target is written against the ledger's own directory, which is the root in the legacy layout."""
    layout = layout or layout_for(live_rel)
    first, last = span
    return (
        "**Archived %d record(s), %s → %s** into [`%s`](%s) — same format, same order, frozen.\n"
        "Losslessness is proved by [`%s`](%s), which re-derives L1/L2/L3 from git; run it rather\n"
        "than trusting this sentence. Written by `%s` v%s.\n\n"
        % (count, first, last, shard_rel, ledger_link(layout, shard_rel),
           verify_rel, ledger_link(layout, verify_rel), TOOL, TRIM_VERSION)
    )


def insert_pointer(front, block):
    """Insert the pointer block immediately before the LAST standalone '---' in front matter, or
    at the end of front matter when there is none. Deterministic and declared, so L2 can confine
    the front-matter diff to exactly this span."""
    lines = front.splitlines(keepends=True)
    hr = None
    for i, s, inside, _info in fence_scan(lines):
        if not inside and s.strip() == "---":
            hr = i
    if hr is None:
        return front + ("\n" if front and not front.endswith("\n\n") else "") + block
    return "".join(lines[:hr]) + block + "".join(lines[hr:])


def apply_regenerated(front, spec, ctx, result):
    """Regenerate declared front-matter fields. Each is COMPUTED, never carried forward, because
    every one of them has already drifted by hand (HANDOFFS.md's own count said 19 while the file
    held 20, and the file's own blockquote admits the number is unguarded).

    Returns (new_front, reversals) where reversals is [(regex, old_value, new_value)] — L2 replays
    it backwards to prove the front-matter diff is confined to exactly these spans.
    """
    out = front
    reversals = []
    for name, rx, fn in spec.regenerated:
        new = fn(ctx)
        m = rx.search(out)
        if not m:
            result.add("FRONTMATTER_FIELD_ABSENT",
                       "declared regenerated field %r not found in front matter — its value cannot "
                       "be kept true. Add it, or remove it from the config." % name)
            continue
        old = m.group(2)
        if old != new:
            result.add("FRONTMATTER_FIELD_REGENERATED", "%s: %s → %s" % (name, old, new))
        out = out[:m.start()] + m.group(1) + new + m.group(3) + out[m.end():]
        reversals.append((rx, old, new))
    return out, reversals


def build_shard(spec, live_rel, shard_rel, records, span, cut_key, layout=None):
    layout = layout or layout_for(live_rel)
    first, last = span
    body = "".join(transform_record(r, layout) for r in records)
    back = posixpath.relpath(live_rel, posixpath.dirname(shard_rel) or ".")   # the live ledger, from the shard
    head = (
        "# %s — archive: %s → %s\n"
        "\n"
        "Retired records from [`%s`](%s), moved here so the live ledger stays small enough to read\n"
        "in one pass. Same format, same newest-on-top order — this is the same ledger, continued.\n"
        "\n"
        "Holds **%d record(s), %s → %s**. Cut key: `%s`. Counts here are computed from the file\n"
        "itself, never carried forward. This shard is frozen: it states no forward-looking rule,\n"
        "because the live file owns those and a copy of one was wrong a day after it was written.\n"
        "\n"
        "---\n"
        "\n"
        % (spec.basename, first, last, live_rel, back, len(records), first, last, cut_key)
    )
    return head + body


LEDGER_ENTRY_TEMPLATE = (
    "### %(date)s · [ad hoc] Ledger trim: `%(live)s` → `%(shard)s` "
    "(%(n)d record(s), %(before)s B → %(after)s B)\n"
    "\n"
    "**Written by:** `%(tool)s` v%(ver)s — a tool action, not a session's judgment.\n"
    "Moved the oldest **%(n)d** record(s) (%(first)s → %(last)s) out of [`%(live)s`](%(live_link)s) into\n"
    "[`%(shard)s`](%(shard_link)s). Losslessness is asserted by L1 (records-zone concatenation), L2 (zone\n"
    "pinning) and L3 (record partition), and is **re-derivable** — run [`%(verify)s`](%(verify_link)s)\n"
    "rather than trusting a digest printed here. Live file %(before)s B → %(after)s B (%(pct)s).\n"
    "\n"
)


def build_ledger_entry(live_rel, shard_rel, verify_rel, n, span, before_b, after_b, today, ledger_rel=None):
    """The entry a trim prepends to the ACTION ledger. Its link targets are written against that ledger's
    own directory (`ledger_rel`'s), which is the root in the legacy layout, so they are not the trimmed
    file's: a HANDOFFS.md trim writes into CHANGELOG.md, and the two sit in one directory only by layout."""
    first, last = span
    base = posixpath.dirname(ledger_rel) if ledger_rel else ""

    def link(rel):
        return posixpath.relpath(rel, base) if base else rel
    pct = "−%.1f%%" % (100.0 * (before_b - after_b) / before_b) if before_b else "n/a"
    return LEDGER_ENTRY_TEMPLATE % {
        "date": today, "live": live_rel, "shard": shard_rel, "verify": verify_rel,
        "live_link": link(live_rel), "shard_link": link(shard_rel), "verify_link": link(verify_rel),
        "tool": TOOL, "n": n, "first": first, "last": last, "ver": TRIM_VERSION,
        "before": "{:,}".format(before_b), "after": "{:,}".format(after_b), "pct": pct,
    }


def insert_ledger_entry(ledger_text, spec, entry, today, result):
    """Prepend the entry at the top of the records zone, under a `## YYYY-MM` heading matching its
    month — creating the heading when the month has turned.

    Returns (text, month_heading_added). The heading, when added, lands in the FRONT MATTER zone
    (it sits above the first record), so it is a declared front-matter insertion and L2 is told
    about it rather than tripping over it.

    A month boundary is reported, not silently smoothed over: the previous month's heading is left
    above the new one, where it heads nothing. The tool never commits, so this is one line for the
    operator to move — which is strictly better than silently re-filing the retained records of the
    old month under the new month's heading, which is what the first draft did.
    """
    z = classify_zones(ledger_text, spec, result)
    if z is None:
        return None, ""
    month = today[:7]
    front = "".join(z.lines[:z.front_end])
    rest = ledger_text[len(front):]
    heading = ""
    if not re.search(r"^## %s\s*$" % re.escape(month), front, re.M):
        heading = "## %s\n\n" % month
        entry = heading + entry
    return front + entry + rest, heading


# =============================================================================================
# The re-runnable proof. A digest without its payload definition and its command is an assertion
# wearing a hash's clothes — the last hand-published one is not reproducible from the artifacts.
# =============================================================================================

VERIFY_TEMPLATE = r"""#!/usr/bin/env bash
# Losslessness proof for @@SHARD@@ — generated by @@TOOL@@ v@@VER@@.
#
# Self-contained and FROZEN: it embeds the record grammar it was written against, so a later change
# to the trimmer cannot silently change what this shard's proof means. Re-derives L1 (records-zone
# concatenation), L2 (zone pinning) and L3 (record partition). Exits non-zero on failure.
# Run it; do not trust a digest. The last hand-published digest for this repo is not reproducible
# from the artifacts it describes, which is the whole reason this file exists.
#
# NOTE: file contents are read by python, never through $(...) — command substitution strips
# trailing newlines, which silently truncates the LAST record and fails L1/L3 on a correct trim.
# That is not hypothetical: it is what the first version of this script did.
set -u
cd "$(git rev-parse --show-toplevel)" || exit 3
LIVE=@@LIVE@@
SHARD=@@SHARD@@
# The walk that lists every commit that ADDED the shard, newest first. Usually there is one, the trim
# commit. A shard deleted and later restored, or a trim reverted and written again under the same
# name, gives more, so which of them is the trim is decided below, by what each took out of the
# ledger: the newest add alone is a restore commit as often as a trim, and judged that way a lossy
# trim read OK (issue #97); the oldest alone is the reverted trim. log.follow is switched off because
# under the user setting log.follow=true git reads a new shard as a COPY of the ledger and answers
# with the commits that added the ledger. A walk that FAILS is not an empty answer: with stderr
# discarded and the failure ignored it read as "empty", and a committed trim was "proved" against a
# working tree that equals HEAD and printed OK having compared nothing.
TRIM_ADDS="$(git -c log.follow=false log --topo-order --diff-filter=A --format=%H -- "$SHARD" 2>/dev/null)" || {
    echo "verify: cannot walk the history for $SHARD -- the proof did not finish; this is not a verdict (exit 3)" >&2
    exit 3
}
export LIVE SHARD TRIM_ADDS
# -I (isolated): no working directory on sys.path and no PYTHON* environment. This script reads the
# tree it checks, and a plain `python3 -` would import a difflib.py or subprocess.py planted at
# the repository root and still end at exit 0. Standard library only, so nothing needs the path.
python3 -I - <<'PYEOF_VERIFY'
import difflib, os, re, subprocess, sys
from collections import Counter

RECORD_KIND = "@@KIND@@"
RECORD_START = r"@@START@@"
FENCE_INFO = "@@INFO@@"
FOOTER_MODE = "@@FOOTER@@"
PREFIX = "@@PREFIX@@"
PARENT_LINKS = @@PARENT@@

# BL-27 fix 1: the same declared front-matter fields assert_L2's reversal exception already knows
# about (design's regenerated-field table), so a line that changed ONLY inside one of these spans
# is not "lost" — every OTHER line still must survive verbatim, unchanged from before this fix.
REGEN_PATTERNS = @@REGEN@@
REGEN = [re.compile(p) for p in REGEN_PATTERNS]

# Issue #93: what a PENDING STUB looks like in this ledger, or '' when it declares none. A frozen
# script cannot consult the trimmer's ledger table, so the marker travels here, beside REGEN. It
# decides only how a failing frontier edit is LABELLED (below); it never turns a failure into a pass.
STUB_PATTERN = @@STUB@@
STUB = re.compile(STUB_PATTERN, re.M) if STUB_PATTERN else None

FENCE = re.compile(r"^(`{3,}|~{3,})(.*)$")
LINK = re.compile(r"\]\(([^)\s]*)\)")
SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.\-]*:")


def scan(lines):
    marker = None
    for i, raw in enumerate(lines):
        s = raw.rstrip("\r\n")
        inside = marker is not None
        m = FENCE.match(s)
        info = ""
        if marker is None:
            if m:
                marker = (m.group(1)[0], len(m.group(1)))
                info = m.group(2).strip()
        else:
            ch, n = marker
            if m and m.group(1)[0] == ch and len(m.group(1)) >= n and m.group(2).strip() == "":
                marker = None
        yield i, s, inside, info


def spans(line):
    r = []
    i = 0
    n = len(line)
    while i < n:
        if line[i] == "`":
            j = i
            while j < n and line[j] == "`":
                j += 1
            t = j - i
            k = j
            while k < n:
                if line[k] == "`":
                    mm = k
                    while mm < n and line[mm] == "`":
                        mm += 1
                    if mm - k == t:
                        r.append((i, mm))
                        i = mm
                        break
                    k = mm
                else:
                    k += 1
            else:
                break
            continue
        i += 1
    return r


def indomain(t):
    return bool(t) and not SCHEME.match(t) and not t.startswith(("#", "/") if PARENT_LINKS else ("#", "/", "../"))


def maplinks(text, fn):
    lines = text.splitlines(keepends=True)
    out = []
    for i, s, inside, _info in scan(lines):
        raw = lines[i]
        if inside or FENCE.match(s):
            out.append(raw)
            continue
        sp = spans(raw)

        def repl(m):
            if any(a <= m.start() < b for a, b in sp):
                return m.group(0)
            new = fn(m.group(1))
            return m.group(0) if new is None else "](" + new + ")"

        out.append(LINK.sub(repl, raw))
    return "".join(out)


def invert(text):
    def back(t):
        if not t.startswith(PREFIX):
            return None
        s = t[len(PREFIX):]
        return s if indomain(s) else None
    return maplinks(text, back)


def zones(text):
    lines = text.splitlines(keepends=True)
    starts, hrs = [], []
    for i, s, inside, info in scan(lines):
        if inside:
            continue
        if RECORD_KIND == "heading" and re.match(RECORD_START, s):
            starts.append(i)
        elif RECORD_KIND == "fence" and info == FENCE_INFO:
            starts.append(i)
        if s.strip() == "---":
            hrs.append(i)
    if not starts:
        return "".join(lines), [], ""
    foot = len(lines)
    if FOOTER_MODE == "separator":
        for i in [h for h in hrs if h > starts[-1]]:
            if "".join(lines[i + 1:]).strip():
                foot = i
                break
    recs = []
    for k, st in enumerate(starts):
        en = starts[k + 1] if k + 1 < len(starts) else foot
        recs.append("".join(lines[st:en]))
    return "".join(lines[:starts[0]]), recs, "".join(lines[foot:])


def unfinished(why):
    # An abort BEFORE the checks is not a verdict. `sys.exit("<text>")` prints the text and exits
    # 1, which is this script's FAIL code, so a proof that had compared nothing read as a trim that
    # lost something. Exit 3 is "the proof did not finish": the code the shell head above uses when
    # it cannot reach the repository root, and the code `--reverify`'s legend gives this case. It
    # is for something the proof CANNOT READ -- a ref or an object this clone lacks, a working-tree
    # file it cannot open, a history walk that fails, a repository root it cannot reach -- and for
    # nothing else: a path merely absent from a commit it CAN read is a finding, see `absent`.
    sys.stderr.write("verify: %s -- the proof did not finish; this is not a verdict (exit 3)\n"
                     % why)
    sys.exit(3)


def absent(why):
    # The opposite mistake, and the worse one: a path that is not in a commit (or a working tree)
    # the proof CAN read is a finding about the trim, not a failure to run. A trim commit that also
    # deletes the live ledger leaves exactly this, and "did not finish" would call a total loss
    # "no verdict". The FAIL code, with the reason as a FAIL line (1.5.0 exited 1 here too).
    print("FAIL: %s" % why)
    sys.exit(1)


def committed(ref, path):
    # `path` as the commit `ref` holds it, or None when `ref` can be read and does not hold it.
    # Three questions, in this order, because they have different answers. Can the commit be read
    # at all (a shallow clone lacks the trim commit's parent)? Can its tree be read, and does the
    # path appear in it? Can the blob be read (a partial clone fetches it on demand)? Only a failure
    # to READ is "did not finish"; a path missing from a readable tree is an answer.
    if subprocess.run(["git", "rev-parse", "--verify", "-q", ref + "^{commit}"],
                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode:
        unfinished("cannot read %s:%s" % (ref, path))
    tree = subprocess.run(["git", "ls-tree", "--name-only", ref, "--", path], stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL)
    if tree.returncode:
        unfinished("cannot read the tree of %s (for %s)" % (ref, path))
    if not tree.stdout.strip():
        return None
    p = subprocess.run(["git", "show", "%s:%s" % (ref, path)], stdout=subprocess.PIPE,
                       stderr=subprocess.DEVNULL)
    if p.returncode:
        unfinished("cannot read %s:%s" % (ref, path))
    return p.stdout.decode("utf-8")


def show(ref, path):
    text = committed(ref, path)
    if text is None:
        absent("%s is absent from %s, a commit this clone can read: there is nothing to account "
               "for the records against" % (path, ref))
    return text


def working(path):
    # `path` as the working tree holds it, or None when it is not there.
    try:
        with open(path, "r", encoding="utf-8", newline="") as fh:
            return fh.read()
    except FileNotFoundError:
        return None
    except OSError as e:
        unfinished("cannot read %s (%s)" % (path, e.strerror or e))


def readf(path):
    text = working(path)
    if text is None:
        absent("%s does not exist in the working tree" % path)
    return text


def anchor(rec):
    # The record's own first content line — its heading for a heading-kind ledger, its first
    # key: value line for a fence-kind one. Used only to LABEL records in the report; nothing
    # below decides pass or fail from it.
    for ln in rec.splitlines():
        s = ln.rstrip()
        if s.strip() and not FENCE.match(s):
            return s.strip()
    return ""


# --- WHICH change is the trim of this shard? (issue #97) --------------------------------------
#
# The trim is a change that took records OUT of the ledger and put them in this shard. The working
# tree against HEAD is asked first (a trim not yet committed, which may reuse the name of a shard
# history already holds), then each commit that added the shard, newest first, against its parent.
# A restore takes nothing out of the ledger, so it is passed over; so is a trim of other records.
# Records are recognised by their first two content lines, not their bytes: a trim that lost or
# altered a record must still be CHOSEN, so that L1 and L3 can report it, and a checkout that only
# changed line endings must not look like a change at all.
def first_two(rec):
    lines = [ln.strip() for ln in rec.splitlines() if ln.strip() and not FENCE.match(ln.rstrip())]
    return tuple(lines[:2])


def trimmed_into_shard(before, after, shard):
    if before is None or shard is None:
        return False
    left = Counter(map(first_two, zones(before)[1])) - Counter(map(first_two, zones(after or "")[1]))
    held = set(first_two(invert(r)) for r in zones(shard)[1])
    return any(key in held for key in left.elements())


def find_trim():
    # (the trim commit, or "" for the working tree; whether one was found; adds passed over)
    held = working(SHARD)
    if held is not None and trimmed_into_shard(committed("HEAD", LIVE), working(LIVE), held):
        return "", True, 0
    for passed, sha in enumerate(ADDS):
        if trimmed_into_shard(committed(sha + "^", LIVE), committed(sha, LIVE), committed(sha, SHARD)):
            return sha, True, passed
    # No change took records from the ledger into the shard. The checks still run, on the oldest
    # add or on the working tree, so that what they can see is reported; the verdict is FAIL below.
    return (ADDS[-1] if ADDS else ""), False, 0


LIVE, SHARD = os.environ["LIVE"], os.environ["SHARD"]
ADDS = os.environ["TRIM_ADDS"].split()
TRIM, FOUND, PASSED = find_trim()
if not FOUND and subprocess.run(["git", "rev-parse", "--is-shallow-repository"], stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL).stdout.strip() == b"true":
    unfinished("this clone is shallow and holds no commit that trimmed records into %s" % SHARD)
if TRIM:
    before, after, shard = show(TRIM + "^", LIVE), show(TRIM, LIVE), show(TRIM, SHARD)
    origin = ("the trim commit " if FOUND else "no trim found; checked the commit ") + TRIM[:7]
else:
    before, after, shard = show("HEAD", LIVE), readf(LIVE), readf(SHARD)
    origin = ("HEAD vs the working tree (trim not yet committed)" if FOUND
              else "no trim found; checked HEAD against the working tree")

bfront, br, bfoot = zones(before)
afront, ar, afoot = zones(after)
sfront, sr, _sfoot = zones(shard)
sr_inv = [invert(r) for r in sr]
fails = []
ran = []
if not FOUND:
    fails.append("no record left %s for %s, in the working tree or in any commit that added the "
                 "shard: there is no trim here to prove" % (LIVE, SHARD))


# --- What the TRIM COMMIT introduced, MEASURED rather than assumed (BL-36) -------------------
#
# This script re-derives from git at commit granularity, and a commit may legitimately carry more
# than the trim: this repository's own close-out practice writes the trim's ledger entry, that
# session's other entries, and the archive move in one commit. Those extra records are new
# content. They were never in `before`, so they make no claim whatsoever about whether an
# archived record survived — and they must not be able to fail a losslessness proof.
#
# The shipped versions of this script skipped them POSITIONALLY, via a constant `INJECTED` baked
# in at generation time as `1 if trims_the_ledger else 0`. That is a 0/1 flag, not a count: it is
# structurally incapable of modelling a commit that lands two records instead of one, so every
# bundled trim failed by construction with zero data loss. Four of this repo's six shipped proofs
# failed exactly that way while an independent identity-keyed re-derivation measured 0 records
# missing at every trim (docs/audits/2026-08-15-bl36-archive-losslessness.md).
#
# So the injected set is measured HERE, from record content: the records present in
# `after + shard` and absent from `before`. This is a different function of the same three
# artifacts — never the difference L1/L3 are about to assert on — so it cannot make those
# assertions vacuous: delete an archived record and it is missing from `have` no matter what else
# the commit added. Occurrences are removed one-for-one, preserving order, so L1 still compares
# bytes in sequence and a REORDER is still a failure.
#
# It deliberately does NOT excuse a record EDITED inside the trim commit. Such a record's
# pre-trim bytes exist nowhere afterwards; it is reported as MISSING and the proof stays red,
# which is BL-27's judgement and is still correct — a real loss has that same shape.
# NAMES: `absent_records` / `added_records`, not the obvious `missing` / `added`. This is a flat
# script -- every binding here is a module global -- and L2's front-matter clause below already
# binds `missing` for its own, unrelated meaning (front-matter LINES that vanished). Calling this
# one `missing` silently rebinds it before L3 reads it, and because L2 usually finds nothing the
# rebind is to [], so L3 skips its own clause and reports a downstream symptom instead. That is
# not hypothetical: it is what the first build of this fix did, and the narrowed loss control
# caught it. Anything added here needs the same namespace check.
have = Counter(ar) + Counter(sr_inv)
added_records = list((have - Counter(br)).elements())
absent_records = list((Counter(br) - have).elements())


def drop_added(seq, remaining):
    out = []
    for r in seq:
        if remaining.get(r, 0) > 0:
            remaining[r] -= 1
        else:
            out.append(r)
    return out


still_to_drop = dict(Counter(added_records))
ar_cmp = drop_added(ar, still_to_drop)
sr_cmp = drop_added(sr_inv, still_to_drop)

# --- L1: records-zone concatenation ---------------------------------------------------------
ran.append("L1")
rebuilt = ar_cmp + sr_cmp
if "".join(rebuilt) != "".join(br):
    fails.append("L1 records-zone concatenation is not byte-identical")

# --- L2: zone pinning. BOTH halves — footer AND front matter. -------------------------------
# The footer half is conditional (a ledger may legitimately have no footer); the front-matter
# half is not, and its absence is why an earlier version of this script printed "L1, L2 and L3
# hold" after running zero L2 assertions on both of this repo's real ledgers.
if bfoot.strip():
    ran.append("L2/footer")
    if afoot != bfoot:
        fails.append("L2 FOOTER is not byte-identical in the live file")
    if bfoot.strip() in shard or bfoot.strip() in invert(shard):
        fails.append("L2 FOOTER migrated into the shard")

ran.append("L2/front-matter")
# Front matter may GAIN declared blocks (the shard pointer, a new month heading); it may not lose
# or reword anything. Every non-blank line of the original must survive verbatim in the new front
# matter, and none of it may have travelled into the shard — UNLESS the only change is confined to
# a declared regenerated field's own value (BL-27 fix 1), the same exception assert_L2 already
# applies via its reversal loop. This is a narrower carve-out than assert_L2's, on purpose: it
# excuses a specific LINE only when it has a same-shaped partner line in the new front matter with
# identical bytes everywhere outside the declared span — an actual reword just outside the field's
# own parens still fails, same as an edit anywhere else in front matter.
def field_reversible(missing_line):
    for rx in REGEN:
        m = rx.search(missing_line)
        if not m:
            continue
        prefix, suffix = m.group(1), m.group(3)
        residue = missing_line[:m.start()] + missing_line[m.end():]
        for al in afront.splitlines():
            am = rx.search(al)
            if (am and am.group(1) == prefix and am.group(3) == suffix
                    and al[:am.start()] + al[am.end():] == residue):
                return True
    return False


# BL-28 fix: exact-line-set membership, not substring containment. `ln not in afront` tested
# whether `ln` occurs anywhere in the whole front-matter TEXT — an append-style edit that keeps
# the original line as a literal prefix of a new, longer line leaves that substring intact and
# reads as "found," so a real change to the line evaded detection. Comparing against the SET of
# exact lines in the new front matter closes that gap without touching field_reversible's own
# separate, correct line-by-line carve-out for the declared regenerated fields.
afront_lines = set(afront.splitlines())
missing = [ln for ln in bfront.splitlines()
           if ln.strip() and ln not in afront_lines and not field_reversible(ln)]
if missing:
    fails.append("L2 FRONT MATTER lost %d line(s), first: %r" % (len(missing), missing[0][:70]))
# Issue #93 fix: whole-line membership, not substring containment. `ln in sfront` and
# `ln in "".join(sr)` asked whether the front-matter line occurs ANYWHERE in the shard's text,
# so an archived record that merely QUOTED it mid-line (in backticks, in a longer line) read as
# the line having travelled into the shard. A migration moves WHOLE lines, so the test is
# membership in the sets of whole lines of the shard's front matter and of its records; the
# `> 24` length filter is kept. Same class of fix as BL-28 just above, on the other clause.
sfront_lines = set(sfront.splitlines())
sr_lines = set("".join(sr).splitlines())
leaked = [ln for ln in bfront.splitlines()
          if ln.strip() and len(ln.strip()) > 24 and (ln in sfront_lines or ln in sr_lines)]
if leaked:
    fails.append("L2 FRONT MATTER leaked %d line(s) into the shard, first: %r"
                 % (len(leaked), leaked[0][:70]))

# --- L3: record partition ---------------------------------------------------------------------
ran.append("L3")
bad = None
if absent_records:
    # The only way a record from `before` fails to appear in `after + shard`: it was dropped, or
    # it was edited (in which case its pre-trim bytes are gone and an edited twin shows up in
    # `added_records`). Both are real; neither is excused. A count mismatch cannot occur here
    # without this firing first — len(rebuilt) is len(br) - len(absent_records) by construction —
    # so there is no separate count clause to state, and none that could ever run.
    fails.append("L3 %d record(s) present before the trim are MISSING from live+shard afterwards"
                 % len(absent_records))
else:
    bad = [i for i, (x, y) in enumerate(zip(br, rebuilt)) if x != y]
    if bad:
        fails.append("L3 record(s) out of order across the move: %s" % bad)

# BL-27 fix 2: a same-commit close-out bundling (a session's own frontier receipt going
# status: pending -> complete, committed together with the archive write) makes position 0 (newest)
# differ between this commit's parent and itself. That bundling is NOT this framework's practice --
# @@APPARATUS@@ says a trim earns its own commit, and issue #93 measured what it costs --
# but sessions have done it, so the proof must still judge it. NOT an exemption: this stays a FAIL,
# loud, because a real loss can have this exact shape too -- only a NOTE naming the pattern, so a
# reader does not mistake it for an unqualified loss. Narrow on purpose: any OTHER record differing
# (bad != [0]) gets no such note.
#
# BL-36 re-expressed the gate in the new vocabulary. It was `bad == [0]` — the record-ALTERED
# shape under the old positional comparison — which is why it never fired for the busier ledger,
# whose bundling produced a count mismatch instead and so failed with no explanation at all
# (audit Finding #4). Additions no longer fail, so that half is gone; what remains is the edit,
# which now presents as exactly one MISSING record that was the frontier, paired with an added
# record carrying the same anchor. Still narrow on purpose: an edit to any other record, or one
# whose anchor changed, gets no such note.
notes = []
if PASSED:
    notes.append(
        "passed over %d newer commit(s) that added the shard and took none of its records out of "
        "%s (a delete and restore looks like this): the verdict above is about the trim, not about "
        "a copy of the shard restored later" % (PASSED, LIVE))
if not FOUND:
    notes.append(
        "a trim takes records out of the ledger and puts them in the shard in one change, and none "
        "is visible: the records may have left the ledger in an earlier commit, the shard may first "
        "appear in a merge commit (the walk reads no merge diffs), or it may hold none of the "
        "records it should. Compare it by hand with the ledger from before the trim.")
frontier_edit = (len(absent_records) == 1 and br and absent_records[0] == br[0]
                 and anchor(absent_records[0]) != ""
                 and any(anchor(a) == anchor(absent_records[0]) for a in added_records))

# Issue #93, cause 1: ONE shape of frontier edit can be NAMED rather than merely noted -- a pending
# stub that this commit finalized. The discriminator is not a guess: it is every one of (a) the
# frontier edit above, (b) the pre-trim record 0 matches the ledger's declared stub marker, (c) the
# record that replaced it no longer does (an edit made while still pending was not a finalize),
# (d) nothing else failed, and (e) the OTHER records are byte-identical and still in order. A stub
# is a claim placeholder meant to be replaced, so what its replacement removed was never data. Any
# one missing and the edit keeps the generic note and exit 1, which is what BL-27 protected: a
# record 0 that was COMPLETE before the trim and differs after it is a real-loss shape.
stub_finalized = False
successor = (next(a for a in added_records if anchor(a) == anchor(absent_records[0]))
             if frontier_edit else None)
# Everything but record 0 is byte-identical and in order across the move. The stub label needs it
# (e), and so does everything below that speaks about record 0 ALONE: the frontier note and the
# diff. Without it an edit to record 0 that also reordered or changed other records printed the
# reassuring note and a diff of record 0 and said nothing of the rest.
others_intact = (rebuilt == br[1:])
if fails and frontier_edit and STUB is not None and STUB.search(absent_records[0]):
    other_fails = [f for f in fails if not (f.startswith("L1 ") or f.startswith("L3 "))]
    stub_finalized = (not STUB.search(successor) and not other_fails and others_intact)

if stub_finalized:
    # The generic L1/L3 pair is this edit's own symptom (record 0's pre-trim bytes are the stub, and
    # they exist nowhere afterwards), and (d) and (e) established nothing else is wrong, so the label
    # REPLACES the pair instead of sitting beside it. Still a FAIL: exit 4, never 0 -- labelled, not excused.
    fails[:] = [f for f in fails if not (f.startswith("L1 ") or f.startswith("L3 "))]
    fails.append("record 0 was a pending stub (%d B) and was finalized in the trim commit; the "
                 "other %d record(s) are byte-identical across the move, in order, and L2 holds"
                 % (len(absent_records[0].encode("utf-8")), len(br) - 1))
    notes.append(
        "exit 4, not 1: a recognised stub finalize is NAMED, but it is still a FAIL, because a "
        "real loss can have this exact shape too. The proof certifies that nothing but record 0 "
        "changed and that record 0 was a stub; it cannot certify that the finalized text is right. "
        "To avoid it, give the trim a commit of its own, never in the same commit that edits record 0.")
elif fails and frontier_edit and not others_intact:
    notes.append(
        "record 0 was edited AND the other record(s) are not byte-identical and in order across the "
        "move (they were reordered, edited or dropped as well), so this is not the shape a bundled "
        "finalize leaves and no diff of record 0 is shown: it would hide the rest. Compare the "
        "shard's records against the parent's by hand.")
elif fails and frontier_edit:
    notes.append(
        "the only missing record is the frontier one (position 0, newest), and an added record "
        "carries the same anchor -- the shape (BL-27) a bundled finalize leaves: record 0 was "
        "edited in the same commit as the archive write, so it differs between this commit's "
        "parent and itself. That bundling is not this framework's practice: give the trim a commit "
        "of its own, never in the same commit that edits record 0. This does NOT confirm "
        "losslessness -- a real loss can have this exact "
        "shape -- so diff record 0 by hand to be sure it is a finalize and not data loss."
        + ("" if STUB is not None else
           " This ledger declares no stub marker, so a pending-stub finalize cannot be told from "
           "any other edit of record 0."))

print("source : %s" % origin)
print("records: %d before = %d retained + %d archived; added by the trim commit: %d"
      % (len(br), len(ar_cmp), len(sr_cmp), len(added_records)))
for m in absent_records:
    print("   MISSING: %s" % anchor(m)[:100])
for a in added_records:
    print("   added  : %s" % anchor(a)[:100])
print("checked: %s" % ", ".join(ran))
for f in fails:
    print("FAIL:", f)
for n in notes:
    print("NOTE:", n)
if frontier_edit and others_intact:
    # Issue #93's first suggestion. The proof cannot judge an edit to record 0 -- a stub finalize and
    # a real loss have the same shape -- but a reader shown the edit can, in seconds. Printed for both
    # shapes the frontier note covers (the recognised stub finalize, exit 4, and the generic edit,
    # exit 1) and for nothing else: a record other than the frontier that differs is a plain loss,
    # and a diff would dress it up -- so is a frontier edit with other records moved as well, where
    # a diff of record 0 alone would hide the rest. Output only; it changes no verdict and no exit
    # status.
    diff = list(difflib.unified_diff(absent_records[0].splitlines(keepends=True),
                                     successor.splitlines(keepends=True),
                                     fromfile="record 0 before the trim commit (its parent)",
                                     tofile="record 0 in the trim commit"))
    print("DIFF: record 0, before the trim commit (-) against the record that replaced it (+), "
          "%d line(s):" % len(diff))
    for ln in diff:
        sys.stdout.write(ln if ln.endswith("\n") else ln + "\n")
if fails:
    sys.exit(4 if stub_finalized else 1)
# State what actually ran, never a blanket claim: on a ledger with no footer the footer clause is
# genuinely inapplicable, and saying "L2 holds" would be asserting something nothing tested.
print("OK: %s hold for %s" % (", ".join(ran), SHARD))
PYEOF_VERIFY
"""


def render_verify(live_rel, shard_rel, kind, record_start, fence_info, footer_mode, regen_patterns,
                  stub_pattern):
    """The proof for one shard, from the plain values that fill VERIFY_TEMPLATE.

    `build_verify` calls this with a ledger spec's values and `--reverify` calls it with the values
    lifted out of a frozen proof, so the two cannot drift: one template, one filler.
    """
    # REGEN travels as a repr()'d list of plain (non-raw) pattern strings, not a wrapped r-string
    # like @@START@@ — spec.regenerated is 0-or-more patterns, and an r-string wrapper only ever
    # holds one. repr() doubles each backslash; the generated script parses that back as a normal
    # (non-raw) Python string literal, which un-doubles it — the round trip restores the exact
    # pattern .compile() would see. Safe only because no config pattern contains a quote character
    # (true of both entries in LEDGERS today); a pattern that did would need a different encoding.
    # The stub marker travels the same way, as one repr()'d string ('' when the spec declares none),
    # under the same caveat.
    layout = layout_for(live_rel)
    out = VERIFY_TEMPLATE
    for key, val in (("@@SHARD@@", shard_rel), ("@@LIVE@@", live_rel), ("@@VER@@", TRIM_VERSION),
                     ("@@TOOL@@", TOOL), ("@@APPARATUS@@", APPARATUS),
                     ("@@PREFIX@@", layout.rebase_prefix), ("@@PARENT@@", repr(layout.parent_links)),
                     ("@@KIND@@", kind), ("@@START@@", record_start), ("@@INFO@@", fence_info),
                     ("@@FOOTER@@", footer_mode), ("@@REGEN@@", repr(list(regen_patterns))),
                     ("@@STUB@@", repr(stub_pattern))):
        out = out.replace(key, val)
    return out


def build_verify(spec, live_rel, shard_rel):
    return render_verify(live_rel, shard_rel, spec.record_kind,
                         spec.record_start.pattern if spec.record_start else "",
                         spec.fence_info or "", spec.footer_mode,
                         [rx.pattern for _name, rx, _fn in spec.regenerated],
                         spec.stub_marker.pattern if spec.stub_marker else "")


# =============================================================================================
# `--reverify` — what does TODAY'S template say about a shard whose proof was written long ago?
#
# A proof is frozen on purpose: it embeds the grammar it was written against, so a later change to
# the trimmer cannot silently change what an old shard's proof means. The cost is that a fix to the
# template never reaches an old proof (issue #93: ten of one adopter's 54 proofs read red on trims
# that lost nothing, and no fix to this file could turn them green). This produces a SECOND verdict
# and leaves the artifact alone: it lifts the grammar out of the frozen script, fills the current
# template, runs it, and writes nothing. The verdict is a claim about today's logic against that
# shard, NOT the artifact that was shipped, and the banner says so.
#
# WHY THE LIFT IS STRICT. The values are spliced into a shell assignment (`LIVE=...`, unquoted) and
# into Python source the proof then EXECUTES. So each line must match, whole, the form VERIFY_TEMPLATE
# writes and anything else is refused by name; a looser lift would make a read-only inspection tool a
# way to run whatever a hostile frozen script says. REGEN and STUB are parsed as literals, never
# evaluated, and re-emitted through repr(), so they cannot carry code.
# =============================================================================================

class ReverifyRefusal(Exception):
    """A frozen proof this tool will not splice into today's template. `code` is the finding."""

    def __init__(self, code, message):
        Exception.__init__(self, message)
        self.code = code


_PATH_TEXT = r"[A-Za-z0-9._/+-]+"
_LIFT_REQUIRED = (
    ("LIVE", "live", r"LIVE=(%s)" % _PATH_TEXT),
    ("SHARD", "shard", r"SHARD=(%s)" % _PATH_TEXT),
    ("RECORD_KIND", "kind", r'RECORD_KIND = "(heading|fence)"'),
    # No quote, and no CR, LF or NUL: the value is spliced into a raw string literal that Python
    # reads from a heredoc. A CR ends the literal (the tokenizer reads it as a newline), so the
    # proof dies with a SyntaxError that bash reports as the FAIL code; a NUL cannot be passed to
    # bash at all. Refused at the lift, they are exit 3 by name.
    ("RECORD_START", "start", r'RECORD_START = r"([^"\r\n\x00]*)"'),
    ("FENCE_INFO", "info", r'FENCE_INFO = "([A-Za-z0-9_-]*)"'),
    ("FOOTER_MODE", "footer", r'FOOTER_MODE = "(separator|none)"'),
)


def _lift_line(text, key):
    """The one line that begins `KEY=` or `KEY = `, or None when there is none. Two is a refusal:
    a proof that says two different things is not one this tool can claim to have read."""
    hits = re.findall(r"^%s(?:=| = ).*$" % key, text, re.M)
    if len(hits) > 1:
        raise ReverifyRefusal("REVERIFY_NOT_LIFTABLE",
                              "%s appears %d times in the frozen proof; refusing to guess which one "
                              "it ran under" % (key, len(hits)))
    return hits[0] if hits else None


def _lift_pattern(key, value):
    """A pattern text that will be spliced into the template: it must compile and must not collide
    with the template's own placeholders (the filler substitutes them one after another, so a
    placeholder inside a value would be rewritten by a later pass). Two things need no check of
    their own: a newline, a CR or a NUL (START's form excludes them; REGEN and STUB go through
    repr(), which escapes them) and a trailing unpaired backslash, which would end START's raw string early but does not
    compile either."""
    if "@@" in value:
        raise ReverifyRefusal("REVERIFY_NOT_LIFTABLE", "%s carries a template placeholder" % key)
    try:
        re.compile(value)
    except re.error as e:
        raise ReverifyRefusal("REVERIFY_NOT_LIFTABLE", "%s is not a valid regular expression: %s" % (key, e))


def lift_grammar(text):
    """Read a frozen proof's grammar back out. Returns a dict with `version` (the trimmer that wrote
    it, or None), `live`, `shard`, `kind`, `start`, `info`, `footer`, `regen` (a list), `stub` (a
    string, or None when the proof predates the line) and `absent` (the soft lines it did not
    carry). Raises ReverifyRefusal, naming the line, for anything it will not splice."""
    m = re.search(re.escape(TOOL) + r" v([0-9][0-9.]*[0-9])", text)
    out = {"version": m.group(1) if m else None, "absent": []}
    for key, field, shape in _LIFT_REQUIRED:
        line = _lift_line(text, key)
        if line is None:
            raise ReverifyRefusal("REVERIFY_NOT_LIFTABLE",
                                  "%s is not in the frozen proof: it predates the grammar lines this "
                                  "tool lifts, or it is not a proof" % key)
        mm = re.fullmatch(shape, line)
        if mm is None:
            raise ReverifyRefusal("REVERIFY_NOT_LIFTABLE",
                                  "%s is not in the form %s writes it: %s"
                                  % (key, TOOL, line[:70]))
        out[field] = mm.group(1)
    for key, field in (("LIVE", "live"), ("SHARD", "shard")):
        if out[field].startswith("/") or ".." in out[field].split("/"):
            raise ReverifyRefusal("REVERIFY_NOT_LIFTABLE",
                                  "%s is not a path inside the repository: %s" % (key, out[field]))
    _lift_pattern("RECORD_START", out["start"])
    # PREFIX follows the ledger's layout (`layout_for`, from the lifted LIVE path): a root ledger's
    # shard sits two directories below the root and climbs "../../", a ledger under methodology/
    # writes its shard one directory below it and climbs "../". A proof written for another layout
    # (a different depth, or ledgers moved under another directory) passes as written and cannot be
    # re-derived here; reading it as a FAIL would be a verdict about
    # neither, so it is refused, by name.
    prefix_line = _lift_line(text, "PREFIX")
    if prefix_line is None:
        raise ReverifyRefusal("REVERIFY_NOT_LIFTABLE",
                              "PREFIX is not in the frozen proof: it predates the link prefix this tool "
                              "re-derives with, or it is not a proof")
    pm = re.fullmatch(r'PREFIX = "([^"\r\n]*)"', prefix_line)
    if pm is None:
        raise ReverifyRefusal("REVERIFY_NOT_LIFTABLE",
                              "PREFIX is not in the form %s writes it: %s" % (TOOL, prefix_line[:70]))
    layout = layout_for(out["live"])
    if pm.group(1) != layout.rebase_prefix:
        raise ReverifyRefusal("REVERIFY_NOT_LIFTABLE",
                              'PREFIX is "%s" in the frozen proof; this tool\'s template writes "%s" (a shard %s): '
                              "the proof was written for a different layout, so re-deriving it here would be a "
                              "verdict about neither"
                              % (pm.group(1), layout.rebase_prefix,
                                 "two directories below the root" if layout is LEGACY
                                 else "one directory below its ledger"))
    for key, field in (("REGEN_PATTERNS", "regen"), ("STUB_PATTERN", "stub")):
        line = _lift_line(text, key)
        if line is None:
            out["absent"].append(key)
            out[field] = [] if field == "regen" else None
            continue
        rhs = line[len(key) + 3:] if line.startswith(key + " = ") else None
        try:
            val = ast.literal_eval(rhs) if rhs is not None else None
        except (ValueError, SyntaxError, TypeError, MemoryError, RecursionError):
            val = None
        shaped = (isinstance(val, list) and all(isinstance(x, str) for x in val) if field == "regen"
                  else isinstance(val, str))
        if not shaped:
            raise ReverifyRefusal("REVERIFY_NOT_LIFTABLE",
                                  "%s is not a plain %s literal: %s"
                                  % (key, "list of strings" if field == "regen" else "string", line[:70]))
        for pat in (val if field == "regen" else [val]):
            if pat:
                _lift_pattern(key, pat)
        out[field] = val
    return out


def stub_pattern_for(live_rel):
    """The stub marker the ledger table declares for a ledger, keyed by basename as the table is;
    '' when it has no entry (a project's own local ledger) or declares none (CHANGELOG.md)."""
    spec = LEDGERS.get(Path(live_rel).name)
    return spec.stub_marker.pattern if spec is not None and spec.stub_marker else ""


def moved_into_new_layout(frozen_rel, now_rel):
    """True when a shard a proof names at `frozen_rel` sits at `now_rel` only because a legacy project
    was moved into methodology/: the legacy archive directory became the new one and the name is the
    same. That move, and no other, leaves it the same shard."""
    return (posixpath.dirname(frozen_rel) == LEGACY.archive_dir
            and posixpath.dirname(now_rel) == NEW.archive_dir
            and posixpath.basename(frozen_rel) == posixpath.basename(now_rel))


def reverify(arg, result):
    path = Path(arg)
    if path.name.endswith(".verify.sh"):
        path = path.with_name(path.name[:-len(".verify.sh")])
    if not path.is_file():
        result.add("FILE_ABSENT", "%s does not exist" % path, exit_code=3)
        return result
    path = path.resolve()
    repo = repo_root(path)
    if repo is None:
        result.add("NOT_A_REPO", "%s is not inside a git work tree" % path, exit_code=3)
        return result
    shard_rel = os.path.relpath(str(path), str(repo.resolve())).replace(os.sep, "/")
    proof = path.with_name(path.name + ".verify.sh")
    if not proof.is_file():
        result.add("REVERIFY_NO_PROOF",
                   "%s has no proof beside it (%s): there is no frozen grammar to lift"
                   % (shard_rel, proof.name), exit_code=3)
        return result
    try:
        g = lift_grammar(read_text(proof))
    except ReverifyRefusal as e:
        result.add(e.code, "%s: %s" % (proof.name, e), exit_code=3)
        return result
    moved = g["shard"] != shard_rel and moved_into_new_layout(g["shard"], shard_rel)
    if g["shard"] != shard_rel and not moved:
        result.add("REVERIFY_SHARD_MISMATCH",
                   "%s names the shard %s, not %s: its grammar was written for a different file, so "
                   "re-deriving this one from it would be a verdict about neither"
                   % (proof.name, g["shard"], shard_rel), exit_code=3)
        return result

    stub = g["stub"]
    result.add("REVERIFY_BANNER",
               "%s: re-derived by %s v%s from the grammar lifted out of its frozen "
               "proof (written by v%s): ledger %s, record kind %s, footer %s. This is a claim about "
               "today's logic against this shard, NOT the artifact that was shipped; the frozen "
               "proof is untouched. Nothing was written."
               % (shard_rel, TOOL, TRIM_VERSION, g["version"] or "?", g["live"], g["kind"], g["footer"]))
    if moved:
        result.add("REVERIFY_SHARD_MOVED",
                   "%s names the shard %s, where the trim wrote it; it is at %s now, where the move "
                   "into %s/ puts a legacy project's shards, so it is the same shard. It is re-derived "
                   "against the paths the proof names, as git recorded them at the trim."
                   % (proof.name, g["shard"], shard_rel, NEW_DIR))
    if "REGEN_PATTERNS" in g["absent"]:
        result.add("REVERIFY_SUBSTITUTED",
                   "REGEN_PATTERNS is not in the frozen proof (it predates the declared regenerated "
                   "fields): re-derived with none.")
    if stub is None:
        stub = stub_pattern_for(g["live"])
        live_name = Path(g["live"]).name
        if stub:
            how = ("supplied from this tool's ledger table by the live basename %s: %r"
                   % (live_name, stub))
        elif live_name in LEDGERS:
            how = ("the ledger table's entry for %s declares no stub marker, so no stub finalize "
                   "is recognised" % live_name)
        else:
            how = ("the ledger table has no entry for %s, so no stub finalize is recognised"
                   % live_name)
        result.add("REVERIFY_SUBSTITUTED",
                   "STUB_PATTERN is not in the frozen proof (it predates the stub label): %s" % how)
    script = render_verify(g["live"], g["shard"], g["kind"], g["start"], g["info"], g["footer"],
                           g["regen"], stub)
    try:
        run = subprocess.run(["bash", "-c", script], cwd=str(repo), stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, encoding="utf-8", errors="replace")
    except OSError as e:
        result.add("REVERIFY_CANNOT_RUN",
                   "bash is needed to run a proof and could not be started: %s" % e, exit_code=3)
        return result
    # A child killed by a signal reports a NEGATIVE status, which `Result.add` would read as "no
    # worse than 0" and let through as a pass. A verdict tool must never turn "did not finish" into
    # "holds", so anything below zero is exit 3 (the proof could not be run to a verdict).
    rc = run.returncode if run.returncode >= 0 else 3
    result.add("REVERIFY_VERDICT",
               "exit %d (0: every assertion holds; 1: a FAIL; 4: a recognised stub finalize, still a "
               "FAIL; 3: the proof did not finish). The proof's own output:\n%s"
               % (rc, _indent(run.stdout.rstrip("\n"))),
               exit_code=rc or None)
    return result


# =============================================================================================
# Atomic writes. A crash must never leave a record in neither file.
# =============================================================================================

def read_text(path):
    """Read verbatim: newline='' keeps CRLF intact, so byte-equality assertions mean what they say.

    Not Path.read_text(newline=...) — that keyword is Python 3.13+, and this file is stdlib-only
    and cross-platform by contract.
    """
    with open(str(path), "r", encoding="utf-8", newline="") as fh:
        return fh.read()


def atomic_write(path, text, executable=False):
    """Write `path` through a temp file and a rename, leaving its permissions as they were.

    An existing file keeps its permission bits and, best effort, its group; a new file gets what any
    ordinary creation gets (0666 & ~umask), so the process's umask decides; `executable` forces 0755.
    `tempfile.mkstemp` is not used because it creates 0600 whatever the umask, and the rename then
    made every trim return a group-shared ledger at 0600 (issue #100). `os.O_EXCL` keeps the
    exclusive create that mkstemp gave; `os.O_BINARY` (Windows only) keeps the bytes unchanged.
    mkstemp's other guarantee is kept too: the temp file is never readable by more than could read
    the file it replaces. It is created with that file's bits (the umask can only narrow them) and
    given that file's group before any text is written; the exact bits are set after the write.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        old = os.stat(str(path))
    except OSError:
        old = None
    for _ in range(100):
        tmp = str(path.parent / (".mtrim-%s.tmp" % os.urandom(6).hex()))
        try:
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0),
                         old.st_mode & 0o777 if old is not None else 0o666)
            break
        except FileExistsError:
            pass
    else:
        raise FileExistsError("no unused temp name beside %s" % path)
    try:
        if old is not None and hasattr(os, "chown"):
            try:
                # The new inode takes the group a new file in this directory gets (the process's, or
                # the directory's on BSD/macOS and in a setgid directory). Give the old one back
                # now, before the text is written: until then the temp file would be in the wrong group.
                os.chown(tmp, -1, old.st_gid)
            except OSError:
                pass                                 # not a member of that group: best effort
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        if executable:
            os.chmod(tmp, 0o755)
        elif old is not None:
            os.chmod(tmp, old.st_mode & 0o777)       # permission bits only: never setuid/setgid/sticky
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


# =============================================================================================
# P1 / P1a — the frontier-poisoning countermeasures.
#
# Phase 0 reconcile computes frontier = git log -1 -- CHANGELOG.md and treats frontier..HEAD as
# the undocumented set. A trim commit rewrites CHANGELOG.md, so it advances that frontier past any
# commit that was never recorded — permanently hiding it. Reproduced end to end (design §8.1).
# =============================================================================================

def _git_status(repo, *args):
    """A git command's exit status, or None when git cannot be run."""
    try:
        return subprocess.run(["git", "-C", str(repo)] + list(args), capture_output=True,
                              check=False).returncode
    except OSError:
        return None


def ledger_outside_git(repo, rel):
    """How the ledger `rel` is out of git: ("ignored" | "never" | "gone", the newest commit that
    touched it or None). None when it is tracked or absent, or when git cannot say."""
    if not (repo / rel).is_file() or _git_status(repo, "ls-files", "--error-unmatch", "--", rel) != 1:
        return None
    sha = git(repo, "log", "-1", "--format=%H", "--", rel) or None
    ignored = _git_status(repo, "check-ignore", "-q", "--", rel)
    if ignored == 0:
        return "ignored", sha
    if ignored != 1:
        return None
    return ("gone", sha) if sha else ("never", None)


def note_ledgers_outside_git(repo, path, result):
    """Name the cause when the ledger being trimmed, or CHANGELOG.md (which P1 reads), is outside
    git. A warning only: no exit status."""
    try:
        own = path.resolve().relative_to(repo).as_posix()
    except (ValueError, OSError):
        own = path.name
    for rel in dict.fromkeys((own, ledger_rel_for(repo))):
        out = ledger_outside_git(repo, rel)
        if out is None:
            continue
        kind, sha = out
        cause = ("is listed in .gitignore and is not tracked" if kind == "ignored" else
                 "is not tracked and no commit has ever recorded it" if kind == "never" else
                 "is no longer tracked (the last commit that touched it is %s)" % sha[:7])
        effect = ("The generated proof reads it as of HEAD, so it exits 1 ('absent from HEAD'), and "
                  "the size-ratio check (SRF) cannot weigh an archive made while it was outside git."
                  if rel == own else
                  "The P1 check takes the reconcile frontier from its newest commit and has no "
                  "history to read.")
        result.add("LEDGER_NOT_IN_GIT",
                   "%s %s. %s This note changes no exit status. To give the trimmer history to "
                   "read, track it (git add -f %s) and commit it." % (rel, cause, effect, rel))


def check_P1(repo, ledger_rel, result):
    frontier = git(repo, "log", "-1", "--format=%H", "--", ledger_rel)
    if not frontier:
        advice = "self-provision and reconcile before trimming"
        out = ledger_outside_git(repo, ledger_rel)
        if out and out[0] == "ignored":
            advice = ("it is listed in .gitignore, so track it (git add -f %s) and commit it, "
                      "then reconcile before trimming" % ledger_rel)
        result.add("P1_NO_LEDGER", "no commit has ever recorded %s — %s" % (ledger_rel, advice),
                   exit_code=2)
        return False
    count = git(repo, "rev-list", "--count", "--no-merges", "%s..HEAD" % frontier)
    n = int(count) if count and count.isdigit() else 0
    if n:
        listing = git(repo, "log", "--no-merges", "--oneline", "%s..HEAD" % frontier) or ""
        result.add(
            "P1_UNDOCUMENTED",
            "the undocumented set is non-empty (%d commit(s) since the ledger frontier %s). A trim "
            "commit advances that frontier and would hide them PERMANENTLY. Reconcile first, then "
            "trim.\n%s" % (n, frontier[:7], _indent(listing)),
            exit_code=2,
        )
        return False
    return True


def check_P1a(ledger_path, spec_for_ledger, expected_after_partition, result):
    """Post-condition: the ledger gained exactly one record, and that record is this trim.

    P1 runs BEFORE the trim commit exists, so it constrains only the commits before it. The FM #27
    hook does not close the remainder: it passes on mere CO-STAGING of the ledger and never checks
    that an entry was ADDED — and a ledger trim co-stages it by construction.

    `expected_after_partition` is the count the ledger would hold if this run wrote NO entry — which
    is len(retained) when the trimmed file IS the ledger, and the ledger's own pre-run count when it
    is not. Getting that wrong is not academic: the first draft of this function compared against the
    ledger's pre-trim count in both cases, and this assertion caught it on the first real write.
    """
    text = read_text(ledger_path)
    z = classify_zones(text, spec_for_ledger, Result(ledger_path))
    after = len(z.starts) if z else -1
    want = expected_after_partition + 1
    if after != want:
        result.add(
            "P1A_LEDGER_ENTRY",
            "post-condition failed: the ledger holds %d record(s), expected %d (one more than the "
            "%d it would hold after the partition alone). Without that entry the trim's very first "
            "act would be to hide itself." % (after, want, expected_after_partition),
            exit_code=2,
        )
        return False
    result.add("P1A_OK", "ledger gained exactly one entry (%d → %d)"
               % (expected_after_partition, after))
    return True



# =============================================================================================
# Issue #93, cause 1 -- the PREVENT half. The generated proof can only NAME a stub finalize after
# the fact (the VERIFY_TEMPLATE's `stub_finalized`); the writer can see the bad state coming. A
# session's claim leaves record 0 as a pending stub, and Phase 3D overwrites it in place, so a trim
# that lands in the finalize's commit makes the proof read record 0 as EDITED. Two orders get there:
#
#   A. the claim is committed and record 0 still carries the stub marker when the trimmer runs;
#   B. the session finalized record 0 FIRST and has not committed it, so record 0 is complete here
#      but HEAD's record 0 was a stub that the working tree no longer holds.
#
# Both are ADVISORY (no exit code, the write proceeds): the finding names the consequence and the
# two ways out and refuses nothing, because a trim that bundles a finalize loses nothing and is
# still the operator's call. It keys on the ledger's declared stub_marker, so a ledger that
# declares none is silent, and it asks whether HEAD's stub is ABSENT from the working ledger (the
# proof's own test), not whether record 0 moved, so a record prepended above an intact stub is quiet.
# What it cannot see: a session that trims by hand-editing never reaches it, and which commit order
# an adopter used is not recoverable from git (the proof sees only a stub in the parent).
# =============================================================================================

# The same words as the proof's notes (VERIFY_TEMPLATE) and FRAMEWORK_APPARATUS.md, pinned together
# by a test: this rule used to live only in the repo's habits, and its verifier contradicted it. It is
# the rule the proof ENFORCES, no stronger: what ends red is a trim that lands in the commit that
# edits record 0 (the finalize that replaces a pending stub). A trim committed on its own while
# record 0 is a stub passes, because record 0 is untouched in that commit; 1.6.0 to 1.8.1 said
# "trim while record 0 is complete -- before the claim, or after the finalize is committed", which
# advised against a safe order.
TRIM_TIMING_RULE = "give the trim a commit of its own, never in the same commit that edits record 0"


def check_stub_frontier(repo, path, spec, records, result):
    marker = spec.stub_marker
    if marker is None or not records:
        return
    live_rel = path.relative_to(repo).as_posix()
    if marker.search(records[0]):
        result.add(
            "FRONTIER_PENDING_STUB",
            "record 0 of %s is a pending stub (it matches this ledger's stub marker): a session has "
            "claimed it and not finalized it. A trim is safe while it stays a stub, provided the trim "
            "goes in a commit of its own: record 0 is then untouched. What ends red is the finalize "
            "landing in the same commit as the trim, which makes the generated .verify.sh read record "
            "0 as EDITED (exit 4: named, because nothing else went missing, but still a FAIL). %s. "
            "Advisory: nothing is refused." % (live_rel, TRIM_TIMING_RULE.capitalize()))
        return
    head = git_bytes(repo, "show", "HEAD:%s" % live_rel)
    if head is None:
        return                      # no committed version to compare: order B cannot be judged
    hz = classify_zones(head.decode("utf-8", "replace"), spec, Result(path))
    if hz is None or not hz.starts:
        return
    h0 = hz.records()[0]
    # \r\n folded on both sides: a checkout that converts line endings must not read as an edit.
    now = {r.replace("\r\n", "\n") for r in records}
    if marker.search(h0) and h0.replace("\r\n", "\n") not in now:
        result.add(
            "FRONTIER_FINALIZE_UNCOMMITTED",
            "HEAD's record 0 of %s is a pending stub and the working tree no longer holds it: it "
            "was finalized or replaced and the change is uncommitted. If that edit and this trim "
            "land in one commit, the generated .verify.sh reads record 0 as EDITED and ends red "
            "(exit 4: named, but still a FAIL). %s: commit the finalize first, then trim. "
            "Advisory: nothing is refused." % (live_rel, TRIM_TIMING_RULE.capitalize()))


# =============================================================================================
# The third order: an uncommitted edit to the FRONT MATTER.
#
# The proof's L2 requires every non-blank line of the parent's front matter to survive verbatim in
# the trim commit's (see `field_reversible` in VERIFY_TEMPLATE for the one exception), while this
# run's own L2 (`assert_L2`) compares the working tree before and after the trim. So a front-matter
# edit that is uncommitted when the trimmer runs is invisible here and fatal to the proof if it
# lands in the trim commit: [L2_OK] at write time, "L2 FRONT MATTER lost N line(s)" afterwards. An
# ACTIVE TASK edit in a notes file's front matter is how it was seen; the proof's rule is general, so
# the guard is too.
#
# ADVISORY like the two above. It runs the proof's own test, no stronger: a non-blank line HEAD's
# front matter holds that the working tree's does not (whole-line membership, so a reorder is
# silent), excused only where the proof excuses it, a declared regenerated field's own value. An
# edit that only ADDS lines is silent because the proof lets front matter gain lines. It is silent
# when HEAD holds no version to compare, as the finalize check is. What it cannot see: an edit
# committed together with an earlier trim, and a trim made by hand.
# =============================================================================================

TRIM_FRONT_MATTER_RULE = "give the trim a commit of its own, never in the same commit that edits the front matter"


def _regenerated_partner(line, spec, now_lines):
    """True when `line` differs from a line of `now_lines` only inside a declared regenerated
    field's value: the proof's `field_reversible`, so the two cannot disagree about the count."""
    for _name, rx, _fn in spec.regenerated:
        m = rx.search(line)
        if not m:
            continue
        residue = line[:m.start()] + line[m.end():]
        for nl in now_lines:
            nm = rx.search(nl)
            if (nm and nm.group(1) == m.group(1) and nm.group(3) == m.group(3)
                    and nl[:nm.start()] + nl[nm.end():] == residue):
                return True
    return False


def check_front_matter_frontier(repo, path, spec, zones, result):
    live_rel = path.relative_to(repo).as_posix()
    head = git_bytes(repo, "show", "HEAD:%s" % live_rel)
    if head is None:
        return                      # no committed version to compare: nothing can be lost
    hz = classify_zones(head.decode("utf-8", "replace"), spec, Result(path))
    if hz is None:
        return
    # splitlines() folds \r\n, so a checkout that converts line endings does not read as an edit.
    now = set(zones.front.splitlines())
    lost = [ln for ln in hz.front.splitlines()
            if ln.strip() and ln not in now and not _regenerated_partner(ln, spec, now)]
    if lost:
        result.add(
            "FRONTIER_FRONT_MATTER_UNCOMMITTED",
            "the front matter of %s has %d line(s) that HEAD holds and the working tree no longer "
            "does (first: %r): an uncommitted edit above the first record. If that edit and this "
            "trim land in one commit, the generated .verify.sh reads those lines as LOST from the "
            "front matter and ends red (\"L2 FRONT MATTER lost\", exit 1) although this tool's own "
            "L2 reports [L2_OK]: the writer compares the working tree before and after the trim, "
            "the proof compares the trim commit with its parent. %s. Commit the front-matter edit "
            "first, then trim. Advisory: nothing is refused."
            % (live_rel, len(lost), lost[0][:70], TRIM_FRONT_MATTER_RULE.capitalize()))


# =============================================================================================
# Zero records — "I found nothing" and "I could not read this" are different answers.
#
# This branch used to give one answer to both, at exit 0, in the words reserved for a fresh seed:
# a 597,717 B ledger holding 130 dated entries and a 1,239,085 B one keying its entries on table
# rows under 8 `## YYYY-MM` group headings were both
# told they held "zero records ... nothing to archive. (A freshly seeded ledger looks exactly like
# this ...)" — byte-identical to what a genuine 324 B seed is told, and with the same exit status,
# so a wrapper reading the code was told everything was fine. Neither file uses the declared
# `### YYYY-MM-DD · [tag]` heading; one uses an em dash, the other keys entries on table rows.
# That is UAT finding F1, and the failure shape is the worst available for a tool whose entire
# justification is that manual trimming does not happen.
#
# Design §6.3's exit table already said `3 | usage error: ... no records`, and this branch shipped
# with no exit code at all. Restoring 3 for the unreadable half is a return to the ratified table.
# KEEPING 0 FOR THE GENUINELY-EMPTY HALF IS ADDED POLICY, labelled here as such: a day-one adopter
# running --check from a hook must not be handed a usage error for a correctly-seeded file, and the
# design's own edge-case list ("zero archivable records → 0 with a stated reason") shows the family
# it belongs to. ZONE_UNCLASSIFIED is the model the refusal copies — refuse, name the evidence,
# print the offending span, and do not guess.
# =============================================================================================

def classify_empty(path, text, spec, result):
    """Decide whether a zero-record file is a fresh seed or a grammar we cannot read."""
    lines = text.splitlines()
    size_bytes = len(text.encode("utf-8"))       # same source and unit as Trigger.size_bytes
    line_count = text.count("\n")                # same unit as evaluate_trigger's line_count
    hits, negations = [], 0
    for i, s, inside, _info in fence_scan(lines):
        if inside:
            continue                             # a fenced example is documentation, not a record
        if spec.content_probe is not None and spec.content_probe.search(s):
            hits.append((i + 1, s))
        if spec.seed_negation is not None and spec.seed_negation.match(s):
            negations += 1

    # `negations` is EVIDENCE, not bookkeeping. The seed's negation test is the seed's own answer to
    # "has anything been recorded below?", so a file that answers yes and still parses to zero
    # records is a mismatch by definition. The first draft computed that answer and discarded it,
    # which left a receipt ledger of bare `session:` blocks — nothing for the probe to see —
    # reporting NO_RECORDS at exit 0: F1 intact in the file this branch had just been widened to
    # cover.
    evidence = bool(hits) or negations > 0

    # THERE IS DELIBERATELY NO SEED-SENTINEL EXEMPTION HERE, and it was tried.
    # An earlier draft let a ledger still carrying METHODOLOGY-SEED-SENTINEL suppress the probe, on
    # the theory that a seed documenting example dates should not be accused of being broken. It
    # left one shape of F1 uncovered — NOT a regression, and the difference matters to whoever reads
    # this next. A 6,150 B ledger with 120 real table-row entries and the sentinel left in place
    # answered `[NO_RECORDS]` at exit 0, because table rows do not match the `^###` negation, so the
    # seal held while 121 probe hits were thrown away. That case behaved identically BEFORE any of
    # this existed; it was never correct, so nothing was re-broken. The defect was a guard whose
    # negation test was narrower than the evidence it suppressed — which is a question about which
    # record shapes were enumerated, not about what changed. A seal you can hold open by choosing a
    # record shape is worse than no seal, because F1's lesson is that silence costs the most.
    # The seeds are protected by the probe being ANCHORED instead: both ship with zero hits, which
    # `TestGrammarMismatchFixtureControls` pins, so a seed edit that would flag every adopter fails
    # in OUR suite rather than at their root. That is the right place to catch it. The accepted cost
    # is stated rather than hidden: an adopter who adds a dated `##` heading or a dated table row to
    # their own front matter, while holding no records, gets a loud false refusal. Loud and wrong is
    # recoverable; quiet and wrong is what this whole finding is about.
    if not (size_bytes > SEED_PLAUSIBLE_MAX_BYTES or line_count > SEED_PLAUSIBLE_MAX_LINES
            or evidence):
        result.add("NO_RECORDS",
                   "%s holds zero records under its declared grammar — nothing to archive. (A "
                   "freshly seeded ledger looks exactly like this, and must not be trimmed.)"
                   % path.name)
        return result

    where = ""
    if hits:
        n, first = hits[0]
        where = ("\n  First line that looks like a record but is not one, at line %d:\n%s"
                 % (n, _indent(first[:200])))
    result.add(
        "GRAMMAR_MISMATCH",
        "%s holds %s B on %s line(s) and NOT ONE record the declared grammar can read. This is a "
        "file this tool cannot parse, not a file with nothing in it — %s. Refusing rather than "
        "reporting an absence.\n  Declared record start (%s): %s\n  Lines matching the looser "
        "content probe: %d%s%s\n  Fix the config entry for this file, or bring the ledger to the "
        "declared grammar. Do not trim until one of those is true."
        % (spec.basename, "{:,}".format(size_bytes), "{:,}".format(line_count),
           "records are visibly present in another shape" if hits else
           ("the ledger's own freshness test says content has been recorded below"
            if negations else "a freshly seeded ledger is small, and this is not"),
           spec.record_kind,
           spec.record_start.pattern if spec.record_start else "```%s" % spec.fence_info,
           len(hits),
           ("" if spec.seed_negation is None else
            " (and %d line(s) matching this ledger's own freshness test)" % negations),
           where),
        exit_code=3,
    )
    return result


# =============================================================================================
# Driver
# =============================================================================================

def evaluate(path, opts, result):
    spec = LEDGERS.get(path.name)
    if spec is None:
        result.add("NO_CONFIG",
                   "%s has no entry in the config table. There is deliberately no generic fallback: "
                   "a generic rule is what would mis-zone a differently-shaped ledger." % path.name,
                   exit_code=3)
        return result
    if not path.is_file():
        result.add("FILE_ABSENT", "%s does not exist" % path, exit_code=3)
        return result
    path = path.resolve()          # relative_to(repo) below needs both sides absolute
    repo = repo_root(path)
    if repo is None:
        result.add("NOT_A_REPO", "%s is not inside a git work tree" % path, exit_code=3)
        return result

    # Every trim writes an entry into the ACTION ledger, wherever the trimmed file sits, so
    # where that ledger is must be settled before anything else reads the tree. A tree that holds it
    # in both places and that the framework anchor does not decide is half-migrated: never guessed.
    ledger_rel, ledger_found = _ledger_resolution(repo)
    if ledger_rel is None:
        result.add("LAYOUT_HALF_MIGRATED",
                   "the action ledger is in both places (%s), and the framework anchor does not decide "
                   "which is authoritative: that needs %s under %s/ and not at the root. This is a "
                   "half-migrated tree. A trim writes an entry into the action ledger and will not "
                   "guess which file that is. Finish the move (the older file is renamed onto the "
                   "newer, or removed) or revert it, then run the trim again."
                   % (", ".join(f.relative_to(repo).as_posix() for f in ledger_found), RUNNER, NEW_DIR),
                   exit_code=2)
        return result
    live_rel = path.relative_to(repo).as_posix()
    layout = layout_for(live_rel)

    text = read_text(path)
    zones = classify_zones(text, spec, result)
    if zones is None:
        return result
    if not zones.starts:
        classify_empty(path, text, spec, result)
        return result

    # Validate --cut before anything else consumes it: the key is interpolated straight into the
    # shard PATH, and `--cut @refs/tags/v1.0` is an ordinary git ref that would otherwise write
    # docs/archive/CHANGELOG-through-refs/tags/v1.0.md — nested, and therefore invisible to the
    # single-level glob that both the rate trigger and this tool use to find their own baseline.
    if opts.cut and not opts.cut.isdigit() and not _safe_cut_key(opts.cut.lstrip("@")):
        result.add("CUT_KEY_UNSAFE",
                   "cut key %r would not produce a flat, single-level shard name. §4.5(b) makes "
                   "the flat %s/<BASENAME>-through-<CUTKEY>.md shape mandatory precisely "
                   "because a nested or differently-cased name is silently excluded from the glob, "
                   "and the trigger then computes against the wrong baseline."
                   % (opts.cut.lstrip("@"), layout.archive_dir), exit_code=3)
        return result

    budget = opts.budget_bytes or spec.budget_bytes
    trigger = evaluate_trigger(repo, path, spec, zones, budget, result)
    result.trigger = trigger

    # PHASE C2: this row now reports the threshold ACTUALLY IN FORCE for this file, and names which
    # arm it is. Reporting READ_CAP_BYTES unconditionally, as it did before, would have printed a
    # number the trigger no longer keys on for a root Class A ledger -- a row that is arithmetic
    # about a threshold nothing uses. The one-read cap is still stated for Class A, because "one
    # Read does not deliver this whole file" stays TRUE and is the reason a reader might still want
    # an explicit offset/limit; it is simply no longer the fault condition.
    if trigger.class_a:
        read_row = ("%s B against a %s B Class A archive threshold (this file is a ROOT ledger the "
                    "trimmer can act on, so the arm is denominated against the %s B hard refusal, "
                    "not against the one-read cap). FOR REFERENCE AND NOT AS A FAULT: it is also "
                    "past the %s B one-read cap, so a whole-file read comes back truncated — but "
                    "delivery is an ordered prefix and this ledger is newest-on-top, so what "
                    "truncates is the OLDEST records" %
                    ("{:,}".format(trigger.size_bytes), "{:,}".format(CLASS_A_FIRE_BYTES),
                     "{:,}".format(READ_REFUSE_BYTES), "{:,}".format(READ_CAP_BYTES))
                    if trigger.size_bytes > READ_CAP_BYTES else
                    "%s B against a %s B Class A archive threshold (ROOT ledger; the arm is "
                    "denominated against the %s B hard refusal, not the %s B one-read cap)" %
                    ("{:,}".format(trigger.size_bytes), "{:,}".format(CLASS_A_FIRE_BYTES),
                     "{:,}".format(READ_REFUSE_BYTES), "{:,}".format(READ_CAP_BYTES)))
    else:
        read_row = ("%s B against a %s B one-read cap (%s tokens x %s B/token, the measured floor)"
                    % ("{:,}".format(trigger.size_bytes), "{:,}".format(READ_CAP_BYTES),
                       "{:,}".format(READ_CAP_TOKENS), MIN_BYTES_PER_TOKEN))
    result.add("TRIGGER_READ",
               read_row +
               ("" if trigger.size_bytes <= READ_REFUSE_BYTES else
                " — AND PAST THE %s B HARD REFUSAL: a default Read of this file returns NO CONTENT "
                "AT ALL, front matter included" % "{:,}".format(READ_REFUSE_BYTES)))
    result.add("TRIGGER_BYTES", "%s B against a %s B budget" %
               ("{:,}".format(trigger.size_bytes), "{:,}".format(budget)))
    if trigger.srf_abstains:
        result.add("SRF_UNDEFINED", trigger.srf_abstains)
    else:
        v, sha = trigger.srf
        lv, lsha = trigger.srf_largest
        if sha == lsha:
            note = ("both boundaries resolve to the same archive, so there is nothing to choose "
                    "between here")
        elif v <= 0 or lv <= 0:
            # A non-positive SRF means the file is now no larger than it was right after that
            # archive — real information, but a ratio between the two is not meaningful.
            note = ("at least one boundary gives a non-positive SRF (the file has not grown back "
                    "past it at all), so the two are not usefully compared as a ratio")
        else:
            note = ("the two boundaries differ by %.2fx on the same file; the refusal below uses "
                    "the MOST RECENT one, which is a policy addition on top of H3 (H3 says \"the "
                    "largest single size drop\") and is labelled as an addition, not dressed as a "
                    "reading" % (v / lv))
        result.add("SRF", "SRF %.4f vs the most recent archive %s; %.4f vs H3's largest-drop "
                          "boundary %s — %s" % (v, sha[:7], lv, lsha[:7], note))

    if trigger.fires or opts.cut is not None:
        note_ledgers_outside_git(repo, path, result)

    if opts.check:
        result.exit = 1 if trigger.fires else 0
        result.add("CHECK", "trigger %s" % ("FIRES" if trigger.fires else "does not fire"))
        return result

    if not trigger.fires and opts.cut is None:
        result.add("NOTHING_TO_DO", "under budget and above the line floor — nothing to do")
        return result

    if not check_P1(repo, ledger_rel, result):
        return result

    if trigger.srf and trigger.srf[0] is not None and trigger.srf[0] >= SRF_RED and not opts.force:
        result.add(
            "SRF_RED",
            "SRF %.4f (RED) against %s. The last archive has been entirely given back; archiving "
            "again resets the LEVEL and not the RATE — see plan §3.3, whose action rule for RED is "
            "\"do not archive again\". Re-run with --force to archive anyway."
            % (trigger.srf[0], trigger.srf[1][:7]),
            exit_code=2,
        )
        return result

    records = zones.records()
    k = choose_cut(zones, spec, trigger, opts.cut, repo, result)
    if k is None:
        return result
    if k <= 0:
        result.add("WOULD_EMPTY",
                   "trimming to satisfy the trigger would leave zero records, which makes the "
                   "receipt checker hard-fail. Floor is one record.", exit_code=2)
        return result

    retained, archived = records[:k], records[k:]
    if not archived:
        result.add("NOTHING_TO_DO", "the computed cut archives zero records")
        return result

    if not check_invertible(archived, result, layout):
        return result

    check_stub_frontier(repo, path, spec, records, result)
    check_front_matter_frontier(repo, path, spec, zones, result)

    dates = [spec.date_of_record(r) for r in archived]
    dates = [d for d in dates if d]
    span = (min(dates), max(dates)) if dates else ("unknown", "unknown")
    cut_key = opts.cut if (opts.cut and not opts.cut.isdigit()) else span[1]
    cut_key = cut_key.lstrip("@")

    # The cut key is interpolated straight into the shard PATH, so it must not be able to carry a
    # separator. `--cut @refs/tags/v1.0` is an ordinary git ref and would otherwise write
    # docs/archive/CHANGELOG-through-refs/tags/v1.0.md — nested, and therefore invisible to the
    # single-level glob that both the rate trigger and this tool use to find their own baseline.
    if not _safe_cut_key(cut_key):
        result.add("CUT_KEY_UNSAFE",
                   "cut key %r would not produce a flat, single-level shard name. §4.5(b) makes the "
                   "flat %s/<BASENAME>-through-<CUTKEY>.md shape mandatory precisely "
                   "because a nested or differently-cased name is silently excluded from the glob, "
                   "and the trigger then computes against the wrong baseline." % (cut_key, layout.archive_dir),
                   exit_code=3)
        return result

    # Cuts are POSITIONAL, so a calendar day can straddle one — 2026-07-30 already appears in both
    # the live file and the existing archive. Say so, because "-through-<date>" reads as a boundary
    # claim and in that case it is only a span label.
    retained_dates = {spec.date_of_record(r) for r in retained} - {None}
    if cut_key in retained_dates:
        result.add(
            "CUT_STRADDLES_DAY",
            "the cut key %s also appears among the RETAINED records, so the shard name is a span "
            "label and not a day boundary. The cut is positional by design (§2.3); pass "
            "--cut <earlier date> if you want a clean calendar seam." % cut_key)

    stem = spec.basename[:-3]
    base_rel = "%s/%s-through-%s.md" % (layout.archive_dir, stem, cut_key)

    # Write-once, and it stays write-once: overwriting would destroy the earlier shard's records
    # while L1/L2/L3 all still pass — they quantify only over THIS run's triple, so it is the one
    # corruption the three assertions cannot see.
    #
    # But REFUSING was the wrong way to enforce it (BL-41). The name is a function of a RECORD
    # DATE while the cut is POSITIONAL, so it is not injective: when two records share a date,
    # distinct cuts derive one name. The old advice — "Disambiguate with --cut" — had no solution,
    # because a date cut key both SELECTS the records and BECOMES the key; there is no second knob
    # to turn. On this repo's own receipt ledger every admissible cut derived the same taken name,
    # and the file sat 14,317 B over its ceiling with no reachable remedy.
    #
    # So a taken name is resolved, not refused. Nothing is overwritten — the loop only ever moves
    # to a name that does not exist — and the rename is REPORTED, because a shard whose name no
    # longer uniquely says "through this date" must not arrive silently.
    shard_rel, suffix = base_rel, 1
    while shard_name_taken_anywhere(repo, posixpath.basename(shard_rel)):
        suffix += 1
        if suffix > SHARD_SUFFIX_MAX:
            result.add("SHARD_EXISTS",
                       "%s and every disambiguation up to -%d are taken. Refusing to overwrite: a "
                       "collision destroys the earlier shard's records while all three assertions "
                       "still pass, because none of them quantifies over any other file in %s. "
                       "Archive by hand, or clear the stale names."
                       % (base_rel, SHARD_SUFFIX_MAX, layout.archive_dir), exit_code=2)
            return result
        shard_rel = "%s/%s-through-%s-%d.md" % (layout.archive_dir, stem, cut_key, suffix)

    if shard_rel != base_rel:
        result.add("SHARD_NAME_DISAMBIGUATED",
                   "%s was taken, so this shard is %s. The date in a shard name is a SPAN LABEL, "
                   "not a unique key — cuts are positional (§2.3) and two records can share a "
                   "date, so more than one shard may legitimately end on the same day. The "
                   "earlier shard is untouched."
                   % (base_rel, shard_rel))

    shard_path = repo / shard_rel
    verify_rel = shard_rel + ".verify.sh"

    plan = TrimPlan()
    plan.retained, plan.archived = retained, archived
    plan.shard_rel, plan.verify_rel, plan.cut_key, plan.span = shard_rel, verify_rel, cut_key, span
    plan.shard_text = build_shard(spec, live_rel, shard_rel, archived, span, cut_key, layout=layout)
    plan.pointer_block = build_pointer_block(spec, shard_rel, verify_rel, len(archived), span, live_rel,
                                            layout=layout)

    front, reversals = apply_regenerated(zones.front, spec, {"retained": len(retained)}, result)
    front = insert_pointer(front, plan.pointer_block)
    live_after_core = assemble_live(front, retained, zones.footer)

    plan.before_bytes = len(text.encode("utf-8"))
    today = opts.today or datetime.date.today().isoformat()
    trims_the_ledger = (live_rel == ledger_rel)

    # The reported "after" size must be the size of the file actually written — and when the trimmed
    # file IS the ledger, the entry stating that size is itself part of it. Iterate to a fixed point
    # rather than publish a figure that is short by the length of its own entry: the number is baked
    # into a frozen dated record, and a hand-typed size in this repo has now been wrong three times.
    plan.after_bytes = len(live_after_core.encode("utf-8"))
    month_heading = ""
    for _ in range(5):
        entry = build_ledger_entry(live_rel, shard_rel, verify_rel, len(archived), span,
                                   plan.before_bytes, plan.after_bytes, today, ledger_rel)
        if trims_the_ledger:
            candidate, month_heading = insert_ledger_entry(live_after_core, spec, entry,
                                                           today, Result(path))
        else:
            candidate, month_heading = live_after_core, ""
        size = len(candidate.encode("utf-8"))
        if size == plan.after_bytes:
            break
        plan.after_bytes = size
    else:
        result.add("SIZE_UNCONVERGED",
                   "the reported live size did not reach a fixed point; refusing to publish a figure "
                   "that is not the size of the file written.", exit_code=2)
        return result
    plan.ledger_entry = entry
    plan.live_after = candidate
    if month_heading:
        prior = re.findall(r"(?m)^## (\d{4}-\d{2})\s*$", live_after_core[:len(front)])
        if prior:
            result.add("LEDGER_MONTH_BOUNDARY",
                       "this entry opens a new month section (%s) while the ledger's front matter "
                       "still ends with ## %s, which now heads nothing. Move that one line below "
                       "the new entry before committing — the tool will not reorder a heading it "
                       "cannot prove is safe to move, and it never commits."
                       % (month_heading.strip(), prior[-1]))
    plan.verify_text = build_verify(spec, live_rel, shard_rel)
    result.plan = plan

    # --- THE ASSERTIONS RUN ON THE ARTIFACTS, NOT ON THE INPUT PARTITION ------------------------
    #
    # This is the whole point, and the first build of this tool got it exactly wrong. It asserted
    # over `records`, `records[:k]` and `records[k:]` — but `records[:k] ++ records[k:] == records`
    # is an IDENTITY, so L1 and L3 could never fire, and L2 was handed the BEFORE footer as its
    # "after" argument, so its clause compared a value with itself. All three were comments shaped
    # like guards: a write path that silently dropped a record printed [L1_OK] [L2_OK] [L3_OK]
    # [WROTE] while the independent verify.sh caught it. Design §6.4 says it plainly — "verify
    # L1/L2/L3 on the in-memory RESULT; only then write" — and the result is these two strings.
    #
    # So: re-parse what is about to be written, with the same grammar, and assert over that.
    shard_zones = classify_zones(plan.shard_text, spec, Result(path))
    live_zones = classify_zones(plan.live_after, spec, Result(path))
    if shard_zones is None or live_zones is None:
        result.add("ARTIFACT_UNPARSEABLE",
                   "the text this run would write does not parse under its own declared grammar — "
                   "refusing to write something the proof could not read back.", exit_code=2)
        return result
    # BL-36 replaced the EXPORTED proof's identically-shaped constant with a measured set, and
    # deliberately left this one alone. The two look alike and are not the same claim. Here the
    # operand is `plan.live_after` — text this function just built — so the count is not an
    # estimate of what some commit will contain: this run injects exactly one ledger entry when
    # it trims the ledger and none otherwise, and it knows which. The exported script has no such
    # knowledge, because it re-derives from a commit that may carry a whole session's other
    # writes. Do not "make this consistent" with the template; consistency here would replace a
    # fact with an inference.
    injected = 1 if trims_the_ledger else 0
    after_records = live_zones.records()[injected:]
    shard_records = shard_zones.records()
    shard_source = [invert_record(r, layout) for r in shard_records]

    ok = assert_L1(records, after_records, shard_records, result, layout)
    ok = assert_L2(zones, live_zones.front, live_zones.footer, plan.shard_text,
                   [plan.pointer_block, month_heading], reversals, result, layout) and ok
    ok = assert_L3(records, after_records, shard_source, result) and ok
    if not ok:
        return result
    result.add("L1_OK", "records-zone concatenation is byte-identical (asserted on the artifacts)")
    result.add("L2_OK", "zones pinned; front-matter diff confined to declared changes")
    result.add("L3_OK", "%d record(s) partitioned; every one byte-identical across the move"
               % len(records))

    if not opts.write:
        result.add("DRY_RUN",
                   "would archive %d of %d record(s) (%s → %s) to %s; live %s B → %s B. Nothing "
                   "written — pass --write."
                   % (len(archived), len(records), span[0], span[1], shard_rel,
                      "{:,}".format(plan.before_bytes), "{:,}".format(plan.after_bytes)))
        return result

    # --- the write: shard first, then live. At no point is a record in neither file. ------------
    ledger_path = repo / ledger_rel
    ledger_spec = LEDGERS.get(Path(ledger_rel).name)
    lz = classify_zones(read_text(ledger_path), ledger_spec, Result(ledger_path))
    # What the ledger would hold if this run wrote NO entry — the partition's own outcome.
    expected_after_partition = len(retained) if trims_the_ledger else (len(lz.starts) if lz else 0)

    atomic_write(shard_path, plan.shard_text)
    result.written.append(shard_rel)
    atomic_write(repo / verify_rel, plan.verify_text, executable=True)
    result.written.append(verify_rel)
    atomic_write(path, plan.live_after)
    result.written.append(live_rel)
    if not trims_the_ledger:
        lt, _lh = insert_ledger_entry(read_text(ledger_path),
                                      ledger_spec, plan.ledger_entry, today, result)
        atomic_write(ledger_path, lt)
        result.written.append(ledger_rel)

    check_P1a(ledger_path, ledger_spec, expected_after_partition, result)
    result.add("WROTE", "archived %d record(s) to %s; live %s B → %s B"
               % (len(archived), shard_rel, "{:,}".format(plan.before_bytes),
                  "{:,}".format(plan.after_bytes)))
    return result


def _ledger_resolution(repo):
    """(repository-relative path of the action ledger, the copies found). The path is None for a tree the
    resolver calls half-migrated. The framework anchor decides a tie without being asked:
    a project's own product changelog may sit at the root beside the ledger. A tree with no
    ledger yet gets the legacy default, as it always did."""
    kind, _directory, found = resolve_layout(repo, LEDGER_NAME)
    if kind == "half":
        return None, found
    if kind == "new":
        return posixpath.join(NEW_DIR, LEDGER_NAME), found
    return LEDGER_NAME, found


def ledger_rel_for(repo):
    return _ledger_resolution(repo)[0]


def report(result, opts):
    print("== %s ==" % result.path)
    for f in result.findings:
        print("  [%s] %s" % (f.code, f.message))
    if result.written:
        print("\n  WRITTEN (uncommitted — this tool never commits):")
        for w in result.written:
            print("    %s" % w)
        prefixes = tuple(d + "/" for d in ARCHIVE_DIRS)
        live = [w for w in result.written if not w.startswith(prefixes)]
        shards = [w for w in result.written if w.startswith(prefixes)]
        print("\n  Rollback:  git checkout -- %s && rm -f %s"
              % (" ".join(live), " ".join(shards)))
        print("  Verify:    bash %s" % (result.plan.verify_rel if result.plan else ""))
        print("  Then commit yourself — one ledger, one shard, one entry, one commit, one revert.")


def main(argv=None):
    p = argparse.ArgumentParser(
        prog=TOOL,
        description="Trim a grow-and-must-be-read ledger into a frozen shard, provably losslessly.")
    p.add_argument("--file", action="append", default=[], metavar="PATH",
                   help="the ledger to trim (repeatable). Required.")
    p.add_argument("--write", action="store_true",
                   help="actually write. Absent -> dry run, which is the default.")
    p.add_argument("--cut", metavar="N|YYYY-MM-DD|@REF", help="override the computed cut point")
    p.add_argument("--budget-bytes", type=int, default=None, help="override the byte budget")
    p.add_argument("--force", action="store_true", help="proceed despite the SRF-RED refusal")
    p.add_argument("--check", action="store_true",
                   help="evaluate the trigger and report; never writes, even with --write")
    p.add_argument("--reverify", metavar="SHARD",
                   help="re-derive a frozen shard's proof under THIS tool's template and print the "
                        "verdict. Read-only: writes nothing. Takes the shard (or its .verify.sh) "
                        "and no other mode flag. Exit is the proof's own (0 holds, 1 a FAIL, 4 a "
                        "recognised stub finalize), or 3 when no verdict was reached: the shard cannot "
                        "be re-derived, or the proof could not read what it needs (a commit or "
                        "object, a file, the history, the repository root).")
    p.add_argument("--today", help=argparse.SUPPRESS)   # test seam: deterministic dates
    p.add_argument("--version", action="version", version=TOOL + " v" + TRIM_VERSION)
    opts = p.parse_args(argv)

    if opts.reverify is not None:
        clash = [flag for flag, on in (("--file", opts.file), ("--write", opts.write),
                                       ("--check", opts.check), ("--cut", opts.cut),
                                       ("--budget-bytes", opts.budget_bytes is not None),
                                       ("--force", opts.force)) if on]
        if clash:
            print("%s: --reverify is read-only and takes its own shard; it cannot "
                  "be combined with %s." % (TOOL, ", ".join(clash)), file=sys.stderr)
            return 3
        result = Result(Path(opts.reverify))
        reverify(opts.reverify, result)
        report(result, opts)
        return result.exit

    if not opts.file:
        p.print_usage(sys.stderr)
        print("%s: --file is required" % TOOL, file=sys.stderr)
        return 3
    if opts.write and not opts.check and len(opts.file) > 1:
        print("%s: one --file per --write. A batched trim has a rollback that "
              "cannot be expressed as one revert, and the 5-file per-commit cap applies regardless." % TOOL,
              file=sys.stderr)
        return 3

    worst = 0
    for f in opts.file:
        result = Result(Path(f))
        evaluate(Path(f), opts, result)
        report(result, opts)
        worst = max(worst, result.exit)
    return worst


if __name__ == "__main__":
    sys.exit(main())
