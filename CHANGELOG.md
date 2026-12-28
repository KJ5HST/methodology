# Changelog — Authoritative Action Ledger

The cumulative, append-only record of **actions taken in this repository** — across backlog
items, repository issues, and ad-hoc work. It is the authoritative answer to *"what was done
here, ever?"*, distinct from the release narrative in [`CLAUDE.md` §Versioning](CLAUDE.md#versioning).

This repository dogfoods its own methodology: every session records its actions here at
close-out (`starter-kit/SESSION_RUNNER.md` Phase 3F), and Phase 0 reconciles the ledger against
`git log` and backfills anything a crashed or out-of-band session missed. Taking an action — any
commit, or any non-commit action (release, tag, PR, upstream issue close, access grant, grooming
decision) — and not recording it is failure mode #27. The rules for this file live in
[`FRAMEWORK_APPARATUS.md` §The Action Ledger](FRAMEWORK_APPARATUS.md#the-action-ledger); the reusable
seed, [`starter-kit/CHANGELOG.md`](starter-kit/CHANGELOG.md), points there.

**Source tag — exactly one per entry**, so the audit in §The Action Ledger — anchored to the entry
heading, and reading any archived shards — enumerates every logged action and proves all three
sources landed:

- `[issue #<N>]` — a repository issue. Issues live in `KJ5HST/methodology`; the fork
  `rmsharp/methodology` has Issues disabled, so entries — authored from either side — cite an
  **absolute URL**, never a bare `#<N>`, and resolve identically from both.
- `[BL-<id>]` — a backlog item, removed from the backlog in the same commit. That backlog is
  [`docs/planning/BACKLOG.md`](https://github.com/rmsharp/methodology/blob/main/docs/planning/BACKLOG.md)
  on fork `main` only — **this repo has no `docs/planning/BACKLOG.md`** — so a `[BL-<id>]` entry here
  records work whose origin lives in the fork.
- `[ad hoc]` — work with no backlog or issue origin: releases, tag/branch ops, PR opens, upstream
  issue closes, access grants, and decline/wontfix/grooming decisions.

**Boundary vs. `CLAUDE.md` §Versioning — so the two ledgers cannot diverge.** §Versioning owns
*released-version semantics* (one narrated entry per shipped version); `README.md` §What's New is
its public restatement. This ledger is the *per-action operational timeline*, including
non-release work (housekeeping, doc-only PRs, adopter coordination, backlog grooming) that
otherwise has no home but raw `git log`. Where the two overlap — a release — this ledger carries a
**one-line pointer** into §Versioning, never a re-narration (cite, don't restate).

Reverse-chronological, newest on top; prepend-only. Month headings (`## YYYY-MM`) start at this
ledger's next new month, and nothing below is retrofitted (§The Action Ledger, *Placement*).

**Archived 96 record(s), 2026-06-25 → 2026-09-26** into [`docs/archive/CHANGELOG-through-2026-09-30.md`](docs/archive/CHANGELOG-through-2026-09-30.md) — same format, same order, frozen.
Losslessness is proved by [`docs/archive/CHANGELOG-through-2026-09-30.md.verify.sh`](docs/archive/CHANGELOG-through-2026-09-30.md.verify.sh), which re-derives L1/L2/L3 from git; run it rather
than trusting this sentence. Written by `methodology_trim.py` v1.5.0.

---

## 2026-12

### 2026-12-23 · [issue #97] The trim proof judges the change that moved records into the shard, not the newest commit that added it (`TRIM_VERSION` 1.10.1)

- **Action:** fixes <https://github.com/KJ5HST/methodology/issues/97>. The frozen proof found the trim commit with `git log
  --diff-filter=A -1 -- <shard>`, the newest commit that added the shard. After a shard is deleted and restored, the newest
  add is the restore commit, in which the ledger did not change, so none of the shard's records counted as archived and a
  trim that had lost a record printed `OK: L1, L2/front-matter, L3 hold`; `--reverify` read the same. In `VERIFY_TEMPLATE`
  (`starter-kit/methodology_trim.py`) the walk now lists every add (`git -c log.follow=false log --topo-order
  --diff-filter=A`) and `find_trim` judges the newest change that took records out of the ledger and put them in the shard:
  the working tree against HEAD first (a trim not yet committed), then each add against its parent, newest first. A restore
  takes nothing out of the ledger and is passed over, and a note says how many were. The issue's first suggestion, the
  OLDEST add, was measured and not taken: after a trim is reverted and written again under the same name the oldest add is
  the reverted trim, and a lossy second trim then reads OK (`test_after_a_revert_the_second_trim_is_the_one_judged` runs
  that narrowed walk and pins it). With no such change the proof now FAILS where it printed OK having compared nothing: a
  shard first added by a merge commit (the walk reads no merge diffs), or added after its records had left the ledger; in a
  shallow clone that is exit 3. `log.follow` is switched off for the walk because under `log.follow=true` git reads a new
  shard as a copy of the ledger and answers with the commits that added the ledger. Measured with the issue's own repro
  script: the last proof exits 0 under 1.10.0 and exits 1 under 1.10.1, naming the missing record.
  `tools/test_methodology_trim.py`: `TestTheProofJudgesTheTrimNotTheNewestAdd`, 14 tests, 11 red on 1.10.0 and all green;
  the helpers `sh` and `run_trim` now give their commands `stdin=subprocess.DEVNULL` (a command that reads an inherited
  stdin once hung a whole run of the file for three days, silently); 334 tests (2 skipped), up from 320; the
  `trimmer-unit-tests` gate 320 → 334, a tightening. Proofs already written keep the old walk; `--reverify` applies this
  one. A patch release: no new finding code, and a trim writes what it wrote, its proof apart.

### 2026-12-23 · [ad hoc] Comments posted on PR #99 (ready to land, five answers, three follow-ups) and issue #97 (open the port once #99 lands)

- **Action (non-commit):** each read back from the API, identical to the text the operator approved.
  [#99](https://github.com/KJ5HST/methodology/pull/99#issuecomment-8001057679): keep the 3600 s budget, drop the rename
  floor to 50%, keep both small fixes in the branch, nothing more to itemise, keep the ratio; asked for a follow-up PR with
  the floor change and three `bin/migrate-layout` fixes (a submodule at `docs/methodology`, CRLF ledgers, header links to
  files that stay). [#97](https://github.com/KJ5HST/methodology/issues/97#issuecomment-8001058845): his port becomes 1.10.1
  after #99.

### 2026-12-23 · [ad hoc] Land PR #99 (in progress)

- **Action:** session S47 claimed on `main`, on the operator's "do it": merge PR #99 at `f1fa1d2` locally, run the whole
  ratchet on a clean clone, push.

### 2026-12-12 · [ad hoc] S46 close-out — five PRs merged, #101 and #95 closed, #99 sent back, #97 left for rmsharp's fix

- **Action:** S46's receipt completed in `HANDOFFS.md`. The reviewers' findings are kept in an internal review in the
  oversight directory. Found and not filed, since this session created nothing new: `LEDGER_MONTH_BOUNDARY`'s advice
  turns the proof red; `bin/check-ledger` misses a heading with no body, a duplicate month heading and a misplaced
  merged block; the unit-test gates read `Ran N tests`, so a suite with failures passes; #103 needs a release note.

### 2026-12-12 · [ad hoc] Comments posted: #102, #104, #103, #98, #96 (landing notes), #101 (closing), #100 (status), #99 (changes)

- **Action (non-commit):** each read back from the API, identical to the approved text apart from a trailing newline,
  with no attribution lines. [#99](https://github.com/KJ5HST/methodology/pull/99#issuecomment-7660695721): the operator's answers (yes to the
  directory, all dashboard changes, the optional commits, one ledger entry) and five fixes before it can land: the
  bash 3.2 heredoc at `bin/tests.sh:1669`, the Python 3.9 crash in `check-layout-literals`, the 3.9 dashboard test,
  `--reverify` on migrated shards, and `close_out_report.py`'s three root-path sites.
  [#100](https://github.com/KJ5HST/methodology/issues/100#issuecomment-7660694197) stays open for F2, F3, F5's hook recipe, F6's warnings, SP2, SP3.
  The others: [#101](https://github.com/KJ5HST/methodology/issues/101#issuecomment-7660693695), [#102](https://github.com/KJ5HST/methodology/pull/102#issuecomment-7660694453),
  [#104](https://github.com/KJ5HST/methodology/pull/104#issuecomment-7660694733), [#103](https://github.com/KJ5HST/methodology/pull/103#issuecomment-7660694986),
  [#98](https://github.com/KJ5HST/methodology/pull/98#issuecomment-7660695228), [#96](https://github.com/KJ5HST/methodology/pull/96#issuecomment-7660695475).

### 2026-12-12 · [issue #97] Not landed: rmsharp's fork fix is the one to take

- **Action (non-commit):** S46 landed the triage's prototype locally as trimmer 1.10.0, then found rmsharp's own fix
  on his fork's `main` (`9c335f03`, 1.9.1, 2026-12-07). It also exits 3 in a shallow clone and sets
  `log.follow=false`, and his fork uses 1.10.0 for another change. On the operator's choice the prototype was dropped
  before the push: `main` reset to the #98 merge, #96 re-merged (`7d132ee`), the trimmer floor set to 280 (`85b8d40`).
  None of it reached origin. [Comment](https://github.com/KJ5HST/methodology/issues/97#issuecomment-7660693952) asks him to send `9c335f03` as a
  pull request numbered after 1.9.0; #97 stays open.

### 2026-12-12 · [ad hoc] Pushed `main` `d50ce29..85b8d40`; GitHub reads #96, #98, #102, #103 and #104 merged

- **Action (non-commit):** S46, on the operator's "push it and post the comments". The push closed #101 (its commit
  says "closes #101") and #95 (#103 says "Fixes #95"). Every PR head was re-read unchanged first. Gates on a clean
  clone of `85b8d40`: `quality_ratchet: 12/12 pass · 0 fail · 0 unmeasured · results fb25d2187d31 · manifest
  72428f7c2188`.
### 2026-12-17 · [ad hoc] PR #99 — a `methodology/` directory for a project's framework files, and `bin/migrate-layout` to move a project there

- **Action:** a project may keep every file the framework puts into it in one directory, `methodology/` (the new
  layout); today 18 sit at its root and 12 under `docs/methodology/` (the legacy layout, which keeps working). The
  manifest's second table, `NEW_LAYOUT`, and `bin/_manifest_reader.py` give each of the 30 files its place there; one
  resolver block, embedded byte for byte in each shipped tool and asserted equal by the suite, decides which layout a
  project is in. `bin/sync --layout auto|legacy|new`, `bin/status`, `bin/check-links --layout`, `bin/check-ledger`,
  `bin/check-handoff`, dashboard 2.22.0, `context_budget.py` 1.4.0, `quality_ratchet.py` 1.5.0,
  `methodology_trim.py` 1.10.0 and `close_out_report.py` 1.2.0 read either layout, and the framework's documents name
  each other by bare file name so they hold in both. `bin/migrate-layout` (canonical-only) moves a legacy project in
  one commit and is a dry run unless `--apply`: every tracked move stays a rename at 90% or better, so
  `git log --follow` reaches the history before the move, and the apply rolls back whole if one does not; the dry run
  rehearses that commit in a clone and names any move the apply would roll back; the links in a ledger's header are
  re-aimed at the new place and no entry is edited; `--reverify` accepts a shard the move carried.
  `bin/check-layout-literals` keeps a tool from naming a root path where it must not. Gates 12 → 18: the new
  `layout-unit-tests`, `checker-layout-unit-tests`, `sync-layout-unit-tests`, `migrate-layout-unit-tests`,
  `migrate-layout-unit-tests-failed` and `layout-literals`; `tests-sh-passed` and `tests-sh-failed` get a 3600 s
  budget because the shell suite outran the ratchet's 600 s default under macOS's bash 3.2 and Python 3.9, where it
  now parses (Test 38). The release version, `README.md` and `CLAUDE.md` are unchanged: release notes would be a
  separate pull request.

### 2026-12-12 · [ad hoc] Ratchet: three floors raised to what the merged tree measures

- **Action:** S46, after PRs #102, #103, #104, #98 and #96. `tests-sh-passed` 262 → 264,
  `context-budget-unit-tests` 148 → 190, `trimmer-unit-tests` 251 → 280; tightenings only. The other gates already
  sit at their measured values (dashboard 229, ratchet 45, close-out 89).

### 2026-12-12 · [ad hoc] Merge of PR #96 — `close_out_report.py`: print and lint the Phase 3G close-out report (canonical-only)

- **Action:** S46. This merge takes rmsharp's `feat/close-out-report-tool` (head `b4af329`, 9 files, 3 commits)
  locally, `--no-ff`, after the #101 removal, which keeps `starter-kit/SAFEGUARDS.md` under its ceiling with the
  new bullet in. Its base (`f34769f`) put its three entries under a second `## 2026-11` and `## 2026-10` far down
  the file; they are moved, as one block in branch order, to the end of this ledger's `## 2026-11` section. Adds the
  `close-out-report-unit-tests` gate (min 89): 12 declared gates. Reviewed in a scratch clone: no false positive on
  receipts S37–S45, writes only under `.git/`. Nits for a follow-up: the stamp counts commits ahead of upstream, so
  a push after the report asks for the same report again; R4 accepts a score anywhere in the text; the predecessor
  label comes from file position; two comments call the tool distributed.

### 2026-12-12 · [issue #93] Merge of PR #98 — trimmer 1.9.0: warn of an uncommitted front-matter edit; two messages and the exit-3 text reworded

- **Action:** S46. This merge takes rmsharp's `feat/trim-session-notes-ledger-issue93` (head `63f8cf2`, 5 files, 2
  commits, rebased on `main` with the `SESSION_NOTES.md` commit withdrawn under #100 (a)) locally, `--no-ff`. Its two
  entries keep their branch place, at the head of PR #94's issue-#93 block under `## 2026-10`; the blank line the
  union drops before them is restored. Reviewed in a scratch clone: the warning fires only where the proof would go
  red, and the three wording follow-ups from the PR #94 comment now say what is true. Found, older than this PR:
  following `LEDGER_MONTH_BOUNDARY`'s advice in the trim commit turns the proof red (`L2 FRONT MATTER lost`).

### 2026-12-12 · [issue #95] Merge of PR #103 — the seed files pass the seed `.context-budget.json`; the tool counts bytes

- **Action:** S46. This merge takes rmsharp's `fix/seed-context-budget-issue95` (head `30cfc3d`, 7 files, 3 commits)
  locally, `--no-ff`; it fixes issue #95 with the three changes asked for on the issue and the `warn` call. A fresh
  sync now exits 1 (the placeholder warning only) where it exited 2. Fixed in the merge, in the branch's own
  entries: a second `## 2026-11` heading, a copy of the 2026-11-27 heading with no body, and "(`VERSION` 1.3.2)"
  in that heading (the code stays 1.3.1). For the next release: counting bytes instead of characters moves one
  local adopter's notes row from ok to over (three lines of 283–291 B), so it needs a note and a `VERSION` bump.

### 2026-12-12 · [ad hoc] Merge of PR #104 — step 3D replaces the previous session's section of `SESSION_NOTES.md` (refs issue #100)

- **Action:** S46. This merge takes rmsharp's `issue100-piece11` (head `f9af858`, 2 files) locally, `--no-ff`; the
  branch carries no ledger entry, so this is its record. It writes the operator's answer (a) on #100 into the
  runner's Phase 3D and the seed's last line: `SESSION_NOTES.md` is transient, and `HANDOFFS.md` is the durable copy
  (a session's 3A evaluation goes with its section; `predecessor_score` keeps it). The runner gains 17 B of headroom.

### 2026-12-12 · [ad hoc] Merge of PR #102 — warn when a checkout is behind its newest release, and three smaller fixes (refs issue #100)

- **Action:** S46. This merge takes rmsharp's `issue100-batch-a` (head `c93f1fe`, 8 files) locally, `--no-ff`; the
  branch carries no ledger entry, so this is its record. It covers #100's F1 (`bin/status` and
  `context_budget.py --remote` compare the checkout with the newest release tag, bounded at 10 s, writing nothing
  and leaving the exit code alone), F5's sentence (a new task after STOP is a new session), F6's trimmer part (a
  gitignored ledger is refused with `LEDGER_NOT_IN_GIT`) and SP1 (a trim keeps the ledger's permission bits).
  Reviewed in a scratch clone: each fix fails on main and passes here. Nits for a follow-up: the "could not read
  origin" reason quotes git's last stderr line, and `check_remote` assumes a synced file sits one folder below
  the checkout root.

### 2026-12-12 · [issue #101] Remove the disclosure gate — `.githooks/commit-msg`, SAFEGUARDS §Disclosure Hook, the `commit-msg-selftest` gate

- **Change:** deletes `.githooks/commit-msg` (canonical-only), the "Disclosure Hook" section of
  `starter-kit/SAFEGUARDS.md` (distributed: adopters lose it on their next `bin/sync`; −769 B), and the
  `commit-msg-selftest` gate in `.quality-gates.json` (12 → 11 declared gates). No live mention is left stale.
- **Loosening, on the record:** removing a declared gate is a loosening. The operator approved it in plan mode in
  S46 (2026-12-12); committed with `--no-verify` because `quality_ratchet.py --precommit` refuses it
  (SAFEGUARDS.md, Blast Radius Limits). Issue #101 is the public record:
  https://github.com/KJ5HST/methodology/issues/101.
- **Why:** a `Co-Authored-By` trailer is credit, not disclosure, and the synced rule outranked adopters who forbid
  AI attribution. Disclosure, where a project wants it, is that project's own policy.

### 2026-12-12 · [ad hoc] Cleanup: land the six open PRs and settle the four open issues (in progress)

- **Action:** session S46 claimed on `main`, on the operator's "clean all this up … land it all": PRs #96, #98, #99,
  #102, #103, #104 and issues #95, #97, #100, #101. One cleanup session, nothing new created. Read-only review agents
  first, then local merges in order, one writer. Each item's comments, closes and push go to the operator as one batch.

## 2026-11

### 2026-11-26 · [ad hoc] S45 close-out — replies posted on #100, #93, #95 and PR #96; #93 closed

- **Action:** S45's receipt completed in `HANDOFFS.md`. All four comments were read back from the API, identical to the
  approved text apart from a trailing newline, with no attribution lines. Next: wait for rmsharp's #95 PR, the #98
  rebase and the #96 description fix.

### 2026-11-26 · [ad hoc] PR #96: reply to rmsharp on his fix commit `b4af329`

- **Action (non-commit):** [comment](https://github.com/KJ5HST/methodology/pull/96#issuecomment-7202534268). GitHub's
  conflict is `CHANGELOG.md` only; with the union driver `b4af329` merges cleanly into `d50ce29`, so no rebase. The
  commit is not reviewed yet. Asks for the description's test count to be fixed (68 → 89).

### 2026-11-26 · [issue #95] Reply: open the fix PR, `warn`, three changes

- **Action (non-commit):** [comment](https://github.com/KJ5HST/methodology/issues/95#issuecomment-7202533701). Design
  call `warn`. Changes: rebase on `main` (Test 35's `--layout legacy` exists only in #99); under #100 (a), the guard
  becomes `^## ACTIVE TASK` with `expect_min: 1, max: 1`; the template states the 800 B purpose floor.

### 2026-11-26 · [issue #93] Closed, with #100 answered (a)

- **Action (non-commit):** [comment](https://github.com/KJ5HST/methodology/issues/93#issuecomment-7202532780), then
  closed as completed. #94 (trimmer 1.8.2) fixed all three causes for `CHANGELOG.md` and `HANDOFFS.md`; `--reverify`
  on the adopter's 54 proofs gives 46 exit 0, 1 exit 4 and 7 exit 1. The 7 are `SESSION_NOTES.md` shards, which stay
  red by design now that the file is transient.

### 2026-11-26 · [issue #100] Reply: `SESSION_NOTES.md` is transient (the operator's answer (a))

- **Action (non-commit):** [comment](https://github.com/KJ5HST/methodology/issues/100#issuecomment-7202532420). Step 3D
  will replace the previous session's section, `HANDOFFS.md` stays the durable copy, and the seed's last line is
  reworded to match. Asks rmsharp to withdraw #98's first commit and rebase the other two on `main`.

### 2026-11-26 · [ad hoc] Reply to rmsharp on #100, #95 and PR #96 (in progress)

- **Action:** session S45 claimed on `main`, on the operator's "reply to him" (all three threads). The operator's
  answer on #100 is (a): `SESSION_NOTES.md` is transient. Drafts are shown to the operator before anything is posted.

### 2026-11-28 · [issue #95] `bin/tests.sh` holds a day-zero pass-control: a fresh sync with the template as `CLAUDE.md` starts with nothing over budget

- **Action:** issue #95, the test it asks for. `bin/sync` into a new project (`--mode=commit --source=local`), the template copied to
  `CLAUDE.md` as BOOTSTRAP.md tells the adopter, then `context_budget.py --status --json` read for the rows over and the finding kinds:
  none over, and the placeholder warning the only finding (the exit is 1, because `LEARNINGS.md` does not exist and that row is
  unmeasured). A paired control plants a 400-byte line in the seed `SESSION_NOTES.md` and expects the same probe to report `line_bytes`.
  On 1.3.1's files the same route exits 2 with `instrument`, `line_bytes` and `protected` findings. `bin/tests.sh` passes 261 → 263.
  No gate floor is raised in this pull request (other open pull requests edit those lines); they can move to 263 and 161 at the merge.

### 2026-11-28 · [issue #95] The seed `SESSION_NOTES.md` and `CLAUDE_TEMPLATE.md` pass the seed `.context-budget.json`

- **Action:** issue #95, findings 1 to 3, with the three changes the maintainer asked for on the issue; the test that holds them is the next
  commit. The seed `SESSION_NOTES.md` wraps its 321-byte line 5 into three lines. The seed config's two structure checks on that file
  (`^## ACTIVE TASK` at most once, `^## ` at least twice) become one, `^## ACTIVE TASK` with `expect_min` 1 and `max` 1: the seed has one `##`
  heading, sessions write `###` records under it, so a file kept to the runner has one, and a restructured file that matches nothing still
  fails as an instrument. The template's Purpose placeholder sits inside a `budget:protected` fence, and its comment states the 800-byte
  floor that applies once the placeholder is replaced. Five unit tests (the three seed rows, the guard, the template's floor); unit suite
  156 → 161; all five red on 1.3.1's seeds and config.

### 2026-11-27 · [issue #95] `context_budget.py` counts the line cap and the purpose floor in bytes, and a placeholder purpose is a warning

- **Action:** issue #95, finding 4 and the alternative under finding 3; the seeds that need them are the next commit. `measure_file`
  compared `len(l)` with `max_line_bytes` and `len(body.strip())` with `protected_min_bytes`, both counts of characters, and printed "B"
  after both. Both now count `len(x.encode())`. A byte count is never smaller than a character count, so the purpose floor can only move
  from refused to passing, the line cap only from passing to refused, and neither moves on an ASCII file. A fenced block that still holds the
  text named by the new config key `protected_placeholder` is a `warn` row (finding kind `placeholder`, remedy "Write your purpose"): it keeps
  its size in the table and the floor is not applied to it. A config without the key is judged exactly as before; the seed config names
  `<project-name>`, which the template's placeholder contains. 8 tests, 4 of them red on 1.3.1 and 4 controls; unit suite 148 → 156.
  `VERSION` stays 1.3.1 and no gate floor is raised here: other open pull requests edit those lines.

### 2026-11-07 · [ad hoc] `close_out_report.py` 1.1.1: read the shipped `HANDOFFS.md` seed the way `bin/check-handoff` does, and excuse Session 1 from a predecessor score

- **Action:** fixes two defects that any project whose `HANDOFFS.md` came from `starter-kit/HANDOFFS.md` hits, and adds 21
  tests (68 → 89). (1) The receipt scanner was one flat regex, so the four-backtick example in the seed's Format section
  counted as the newest receipt: the report command refused (`newest receipt (S<N>) is <pending | complete>`) however
  complete the real newest receipt was, and `--hook` allowed every Stop without saying so. `parse_receipts` now follows
  `bin/check-handoff`'s block rule: a fenced region opened by anything but a `handoff` fence is skipped whole, to a bare
  closer at least as long as its opener; a receipt closes at the first bare run of three or more backticks, and one never
  closed runs to the end. Windows line endings and a trailing blank on the opener now parse too, and a ledger with no
  receipt at all no longer raises in the hook. (2) The seed tells Session 1 to leave `predecessor_score` out, and the tool
  refused a newest receipt without one; Session 1 now prints `n/a, first session` and the lint accepts that line. Only an
  S1 receipt whose key is absent or blank is excused. **Tests:** the tool and the hook run on the real seed and on
  Session 1; `ParityWithCheckHandoff` fails on the first ledger where the tool and `bin/check-handoff` disagree about what
  the receipts are, because the scanner is written twice (the checker is canonical-only, the tool is copied); three new
  hook mutants each break one decision and must turn a named row red. Gate `close-out-report-unit-tests` raised 68 → 89;
  `tests-sh-passed` is unchanged, since `bin/tests.sh` counts the suite as one pass.

### 2026-10-20 · [ad hoc] Phase 3G close-out report tool: where adopters find it (layer 2 of 2)

- **Action:** points adopters at the tool. `starter-kit/SAFEGUARDS.md` §Close-Out Completeness Hook gains one bullet
  (+544 B): the tool is canonical-only, copy it to the project root; what `--check` and `--hook` do. `starter-kit/BOOTSTRAP.md`
  Step 10 gains the Claude Code settings snippet (`.claude/settings.local.json`, untracked), checked to parse as JSON.
  `README.md`'s tree and `CLAUDE.md`'s tables list the tool and its tests. **Deliberately not done:** no
  `bin/_manifest.py` row, so `bin/sync` does not deliver it. A row fails five checks in `tools/test_methodology_dashboard.py`
  (the dashboard keeps three cross-references to the manifest), so distributing the tool is a separate, larger change;
  `SESSION_RUNNER.md` is untouched.

### 2026-10-20 · [ad hoc] Phase 3G close-out report tool: `starter-kit/close_out_report.py`, its tests and its gate (layer 1 of 2)

- **Action:** adds the tool that prints and lints the close-out report `starter-kit/SESSION_RUNNER.md` §3G asks for, so a
  session no longer hand-formats it. `python3 close_out_report.py --deliverable … --outcome … --well … --badly …
  --predecessor … --next …` renders the report from the newest `HANDOFFS.md` receipt and from git (session, date, both
  scores, HEAD, uncommitted count, the gate-run citation); `--check FILE` lints a message against seven shape rules;
  `--hook` is an optional Claude Code Stop / SessionStart hook that asks a session to print the generated report when its
  final message is not one (it only ever adds a message: every uncertainty resolves to allow, an internal error exits 0).
  Python 3 standard library only. 68 tests in `tools/test_close_out_report.py`, including a property test that renders and
  lints a report for every complete receipt this repository keeps (38 today) and, for the hook, a table of decisions
  plus mutants that each break one decision and must turn a named row red. Wired into `bin/tests.sh`; gate
  `close-out-report-unit-tests` (min 68) added and `tests-sh-passed` raised 261 → 262, measured on the tree.
  Canonical-only: adopters copy it, as with `bin/check-handoff`; the document pointers are layer 2.

## 2026-10

### 2026-10-24 · [ad hoc] S44 close-out — merged branch feat/sync-manifest-at-ref deleted

- **Action (non-commit):** closes the S44 claim entry. `git branch -d` (the safe form, which refuses an unmerged
  branch) and `git push origin --delete`; after `fetch --prune` no ref remains, and the GitHub API returns 404 for the
  branch. Its commits stay reachable from `main` through `e107356`.

### 2026-10-24 · [ad hoc] Delete the merged branch `feat/sync-manifest-at-ref` (in progress)

- **Action:** session S44 claimed on `main`, on the operator's "delete it". The branch is PR #91's (D8), merged at
  `e107356`; local and origin both point at `9ac2d4b`, 0 commits ahead of `main`.

### 2026-10-24 · [ad hoc] S43 close-out — PR #94 comment posted

- **Action:** S43's receipt completed in `HANDOFFS.md`. Next: wait for rmsharp's `SESSION_NOTES.md` PR and any reply
  on issue #97.

### 2026-10-24 · [ad hoc] PR #94: comment to rmsharp after the merge — calls (a)–(d) answered

- **Action (non-commit):** S43, with the operator's OK on the full text:
  [comment](https://github.com/KJ5HST/methodology/pull/94#issuecomment-6390853199), read back from the API
  (identical). It reports the merge (`d32c6c0`), answers rmsharp's four calls (keep refusing a foreign `PREFIX`; the
  front-matter warning goes in the second PR; `1670c5d` kept; open the second PR now), lists three wording
  follow-ups, and points to issue #97.

### 2026-10-24 · [ad hoc] PR #94: comment to rmsharp after the merge (in progress)

- **Action:** session S43 claimed on `main`. Post the operator-approved comment on merged PR #94: answers to
  rmsharp's calls (a)–(d), three small follow-ups, and a pointer to issue #97.

### 2026-10-24 · [ad hoc] S42 close-out — PRs #92 and #94 merged, issue #97 opened

- **Action:** closes the S42 claim entry (*Merge PRs #92 and #94; open an issue for a trim proof false OK (in
  progress)*). Three actions, entries below. `main` pushed; GitHub reads both PRs MERGED (2026-10-24T23:06:54Z).
  Issue #93 stays open: its `SESSION_NOTES.md` shards are the follow-up PR's. A comment to rmsharp on #94 is drafted
  for the operator, not posted.

### 2026-10-24 · [ad hoc] Opened issue #97 — the trim proof reads OK after a lossy trim if the shard is deleted and restored

- **Action (non-commit):** S42, on the operator's "open the new issue":
  [issue #97](https://github.com/KJ5HST/methodology/issues/97), read back from the API. The proof's walk
  (`git log --diff-filter=A -1`) takes the newest commit that added the shard, so after a delete and a restore it
  judges the restore commit and prints OK. Present since 1.5.0. A self-contained repro is in the issue; taking the
  oldest add instead gives exit 1 on it (measured).

### 2026-10-24 · [ad hoc] Merge of PR #94 — trimmer 1.8.2 (refs issue #93)

- **Action:** S42. `d32c6c0` merges rmsharp's `fix/trim-verify-false-red-issue93` (range `f34769f..1670c5d`, 14
  commits, each with its own entry carried by the merge) locally, `--no-ff`, `CHANGELOG.md` by union; every line
  the branch added to the ledger survives. Not in it: the `SESSION_NOTES.md` ledger entry, which follows in its own
  PR. Gates on the merged tree, in a clean clone: `quality_ratchet: 12/12 pass · 0 fail · 0 unmeasured · results
  b49e29a9e5ea · manifest 06181a10ec42`.

### 2026-10-24 · [ad hoc] Merge of PR #92 — v4.2 release documentation

- **Action:** S42. `2e9cad5` merges rmsharp's `docs/release-v4.2` (range `f34769f..8a232bb`, 2 commits; their
  entries — the release documentation and *Recorded: v4.2 tagged and released by rmsharp* — carried by the merge)
  locally, `--no-ff`, `CHANGELOG.md` by union. The `v4.2` tag stays at `f34769f`.

### 2026-10-24 · [ad hoc] Merge PRs #92 and #94; open an issue for a trim proof false OK (in progress)

- **Action:** session S42 claimed on `main`, on the operator's "do the merges. open the new issue". Both heads were
  verified first: #92 at `8a232bb` (rmsharp's three fixes) and #94 at `1670c5d` (all nine review points fixed,
  `SESSION_NOTES.md` split out). Merge locally, `--no-ff`, #92 first; gates on the merged tree.

### 2026-10-18 · [ad hoc] S41 close-out — PR #94 review comment posted

- **Action:** S41's receipt completed in `HANDOFFS.md`. Next: wait for rmsharp's fixes, then merge #92 and #94
  locally.

### 2026-10-18 · [ad hoc] PR #94: review comment to rmsharp — request changes

- **Action (non-commit):** S41, with the operator's OK on the full text:
  [comment](https://github.com/KJ5HST/methodology/pull/94#issuecomment-6258571753), read back from the API
  (identical). It asks for two fixes before merge (exit 3 masks a total loss; `--reverify` imports modules from the
  checked tree, fix `python3 -I`) and for the `SESSION_NOTES.md` table entry to be split into its own PR, plus
  items 4–9.

### 2026-10-18 · [ad hoc] PR #94: review comment to rmsharp (in progress)

- **Action:** session S41 claimed on `main`. Post the operator-approved review of PR #94 (head `1082d3b`): request
  changes. Two fixes before merge (exit 3 masks a total loss; `--reverify` imports modules from the checked tree), and
  a request to split the `SESSION_NOTES.md` table entry into its own PR.

### 2026-10-18 · [ad hoc] S40 close-out — PR #92 review comment posted

- **Action:** S40's receipt completed in `HANDOFFS.md`; next step is to wait for rmsharp's fixes, then merge locally
  with one entry and one receipt for the merge.

### 2026-10-18 · [ad hoc] PR #92: review comment to rmsharp — three text fixes before merge; leave the `v4.2` tag

- **Action (non-commit):** S40, with the operator's OK on the full text:
  [comment](https://github.com/KJ5HST/methodology/pull/92#issuecomment-6257621669), read back from the API (body
  identical to the approved text). It asks for three fixes before merge: the release notes describe two branch-only
  defects (`9b69070`) as shipped; the release needs its own ledger entry; and the adopter line should say D8 lives in
  non-distributed `bin/`. It also answers the PR's question: leave `v4.2` (lightweight) at `f34769f`.

### 2026-10-18 · [ad hoc] PR #92: review comment to rmsharp (in progress)

- **Action:** session S40 claimed on `main`. Post the operator-approved review of PR #92 (head `fa2bb5d`): three text
  fixes before merge (release notes describe two branch-only defects as shipped; the release has no ledger entry of
  its own; the adopter line omits that D8 lives in non-distributed `bin/`), and the answer on the tag: leave `v4.2`
  at `f34769f`.
### 2026-10-03 · [ad hoc] v4.2 release documentation — `CLAUDE.md` §Versioning and README What's New

- **Action:** `CLAUDE.md` *Current version* v4.1 → v4.2 and the v4.2 §Versioning entry; `README.md` What's New in
  v4.2 (PR #91 / D8, which v4.1 named as not yet released). Tag and GitHub Release `v4.2` were created at `f34769f`
  (261 passed / 0 failed; ratchet 12/12). The release itself: [`CLAUDE.md` §Versioning](CLAUDE.md#versioning) v4.2
  (pointer, not re-narrated).

### 2026-10-03 · [ad hoc] Recorded: v4.2 tagged and released by rmsharp

- **Action (non-commit):** rmsharp tagged `v4.2` at `f34769f` (a lightweight tag; v3.8–v4.1 are annotated) and
  published its [GitHub Release v4.2](https://github.com/KJ5HST/methodology/releases/tag/v4.2) (created
  2026-10-03T01:37:10Z, published 02:55:21Z), with the README and §Versioning entries deferred to the release
  documentation entry above. Gate run at the tagged commit: 261 passed / 0 failed; ratchet 12/12. The tag stays at
  `f34769f` when those notes merge: a moved tag does not reach clones that already hold it. The release:
  [`CLAUDE.md` §Versioning](CLAUDE.md#versioning) v4.2.

### 2026-10-26 · [issue #93] A third write-time warning: an uncommitted edit to a ledger's front matter (`TRIM_VERSION` 1.9.0)

- **Action:** the maintainer's answer on #94 (b) was to put the front-matter warning in the second pull request; his review had
  observed that an `ACTIVE TASK` edit in the trim commit fails L2 after the trimmer printed `L2_OK`. The cause: the proof's L2
  requires every non-blank line of the parent's front matter to survive verbatim in the trim commit (a declared regenerated
  field's own value excepted), while the writer's `assert_L2` compares the working tree before and after its own run, so an edit
  above the first record that is uncommitted at write time is invisible to the writer and lost to the proof.
  `starter-kit/methodology_trim.py` gains `check_front_matter_frontier`, called beside `check_stub_frontier`: it runs the proof's
  test at write time against HEAD's copy and, when lines are lost, adds `FRONTIER_FRONT_MATTER_UNCOMMITTED` (advisory, exit 0,
  nothing refused). The finding gives the count, quotes the first lost line, says the proof will end red ("L2 FRONT MATTER lost")
  although the writer reports `[L2_OK]`, and gives the way out: commit the front-matter edit first, then trim in a commit of its
  own. It is silent where the proof is: an edit that only adds lines, blank lines, a reorder (whole-line membership), a declared
  regenerated field's value alone (the `holds **N**` count), converted line endings, a HEAD that holds no version of the ledger
  and a HEAD the grammar cannot classify. `FRAMEWORK_APPARATUS.md`'s timing-rule paragraph names the third warning.
  `tools/test_methodology_trim.py`: `TestWriteTimeGuardForAFrontMatterEdit`, 18 tests, and one test that pins the rule's words
  between the writer and the document. The consequence the finding names is measured, not assumed: the write reports `[L2_OK]`
  and the committed trim's proof then exits 1 with `L2 FRONT MATTER lost 1 line(s)`, while the advised order exits 0. Mutation
  round on the new function: 12 mutants, 11 killed; the survivor ignores the regenerated pattern's prefix group, which is literal
  text in every declared pattern, so it cannot differ between two lines that matched the same pattern (equivalent). 251 tests (2
  skipped), up from 232; the `trimmer-unit-tests` gate 232 → 251, a tightening. A minor release: a new finding code. Not done
  here: an edit that was committed together with an earlier trim, and a trim made by hand, are not seen.

### 2026-10-26 · [issue #93] The maintainer's three follow-ups on the merged pull request: two messages and three exit-3 statements say what is true (`TRIM_VERSION` 1.8.3)

- **Action:** after merging #94 the maintainer listed three small follow-ups "for that PR or a separate one"; they go in this
  pull request. (1) `--reverify`, re-deriving a proof written before the stub label, said "the ledger table declares none for the
  live basename" for a file the table has no entry for at all; it now says "has no entry for <file>" for that case and "the ledger
  table's entry for <file> declares no stub marker" for `CHANGELOG.md`, whose entry declares none on purpose. (2) The `PREFIX`
  refusal's reason read "rebased for a different depth", which does not fit an adopter whose ledgers moved to `methodology/`
  (`LIVE=methodology/CHANGELOG.md`); it now reads "the proof was written for a different layout". (3) Three statements of what exit
  3 means were incomplete: the `unfinished` comment in `starter-kit/methodology_trim.py` ("and for nothing else"), the `--reverify`
  legend (3 only for a shard that cannot be re-derived) and `FRAMEWORK_APPARATUS.md` §The shard convention. They now name an
  unreadable working-tree file, a failed history walk and an unreachable repository root as well as an unreadable ref or object,
  and the document says that a proof written before 1.8.1 is frozen and exits 1 where git cannot read the commit or object
  (measured by running a proof written by each trimmer in a depth-1 clone: 1.8.0 exits 1, 1.8.1 and this version exit 3).
  `tools/test_methodology_trim.py`: five tests, each red against the old wording first (two for the substitution, one for the
  `PREFIX` refusal, one for the legend, one pinning the two `FRAMEWORK_APPARATUS.md` sentences); 232 tests (2 skipped), up from
  227; the `trimmer-unit-tests` gate 227 → 232, a tightening. A patch: wording only, so no exit code, finding code or verdict
  changes. The front-matter warning the maintainer asked to have in this pull request is the next commit.

### 2026-10-19 · [issue #93] A failed history walk is "the proof did not finish", not a pass; found while testing, not in the review (`TRIM_VERSION` 1.8.2)

- **Action:** not one of the maintainer's nine points; found while writing the tests for the first. The proof finds the trim
  commit with `git log --diff-filter=A -1 -- <shard>` and discarded both its stderr and its failure. An EMPTY answer means the
  shard is not in history yet (an uncommitted trim, proved against HEAD); a walk that FAILS, such as a treeless partial clone
  whose remote is gone or a damaged object store, read the same way, so a committed trim was proved against a working tree
  that equals HEAD and the proof printed `OK: L1, L2/front-matter, L3 hold` having compared nothing. Measured
  (`docs/planning/pr94-response-evidence/finding_history_walk_failure.py`): with the parent's root tree deleted from the object
  store, the proof exits 0 with OK under 1.5.0, 1.8.1 and the tree before this commit. The shell head now ends
  `|| { ... exit 3; }`: a failed walk is exit 3 with its reason. `tools/test_methodology_trim.py`:
  `TestAFailedHistoryWalkIsNotAnUncommittedTrim`, 3 tests (a committed trim proved against its commit; an uncommitted one still
  proved against HEAD; the failed walk at exit 3 with neither OK nor "not yet committed"); 227 tests (2 skipped), up from 224;
  the `trimmer-unit-tests` gate 224 → 227, a tightening. 2 mutants (the failure ignored, the failure at exit 1) killed. This
  commit is separable: drop it and the nine points stand. A patch release.

### 2026-10-19 · [issue #93] The timing rule is the one the proof enforces, no stronger (`TRIM_VERSION` 1.8.2)

- **Action:** the first half of the maintainer's fourth point. 1.6.0 to 1.8.1 said "trim while record 0 is complete -- before
  the claim, or after the finalize is committed -- never in the same commit", and `FRONTIER_PENDING_STUB` advised finalizing
  first or trimming before the claim. Measured (`verify_points.py` point 4a): a trim committed on its own while record 0 is a
  pending stub gets a passing proof, exit 0, because record 0 is untouched in that commit; the warning advised against a safe
  order. The rule is now what the proof enforces: **give the trim a commit of its own, never in the same commit that edits
  record 0.** One wording, pinned in the same words in `TRIM_TIMING_RULE`, the proof's two notes, both write-time warnings and
  `FRAMEWORK_APPARATUS.md`, which now also says what is fine (a trim committed on its own while record 0 is a stub).
  `FRONTIER_PENDING_STUB` says a trim is safe while it stays a stub provided it goes in a commit of its own, and no longer
  advises "either finalize first or trim before the claim". Wording only: no verdict, no exit status and no finding code
  changes. The second half of that point, an `ACTIVE TASK` edit in the trim commit failing L2 after the trimmer printed `L2_OK`,
  concerns `SESSION_NOTES.md`'s mutable front matter and goes with that file's own change. `tools/test_methodology_trim.py`:
  `TestTheTimingRuleIsTheOneTheProofEnforces`, 3 tests (the passing trim-alone proof; the warning's words; the constant and
  template carry no retired phrase), and the older pinned-wording tests updated to the new phrase; 224 tests (2 skipped), up
  from 221; the `trimmer-unit-tests` gate 221 → 224, a tightening. 4 mutants (the old constant, the old warning advice, the old
  stub note, the old generic note) all killed. A patch release. Historic entries above that quote the old wording are left as
  written: a committed entry is never edited.

### 2026-10-19 · [issue #93] Every kind of other failure is pinned against the stub label (tests only; `TRIM_VERSION` unchanged)

- **Action:** the maintainer's ninth point. The stub label needs "nothing else failed": `other_fails` is every failure that is
  not L1 or L3, which is the L2 family in four kinds (a front-matter line lost, a front-matter line leaked into the shard, the
  footer altered, the footer migrated into the shard). One test pinned the first. Measured on the 1.8.1 tree: narrowing
  `other_fails` to `L2 FRONT MATTER lost` survived the whole suite (mutants M1 here), and so did "all L2", which is equivalent
  (every failure string starts with `L1`, `L2` or `L3`, so it selects the same set). No code changes.
  `tools/test_methodology_trim.py`: `TestTheStubLabelNeedsEveryKindOfOtherFailureToBeAbsent`, 5 tests: for HANDOFFS.md a stub
  finalize alone (control, exit 4) and with a front-matter line leaked into the shard (exit 1, no label); for a ledger with a
  footer (the CHANGELOG fixture with a stub marker declared on the frozen proof, because the shipped CHANGELOG.md declares
  none) the control, the footer altered and the footer migrated into the shard (exit 1, no label). 221 tests (2 skipped), up
  from 216; the `trimmer-unit-tests` gate 216 → 221, a tightening. 8 mutants of `other_fails` (narrowed to each single kind,
  to each pair or triple, and emptied) all killed; the equivalent one survives, as it must.

### 2026-10-19 · [issue #93] The frontier note and the record-0 diff are printed only when no other record moved (`TRIM_VERSION` 1.8.2)

- **Action:** the maintainer's eighth point. The generic note ("the only missing record is the frontier one ... the shape a
  bundled finalize leaves") and the record-0 diff speak about record 0 alone, but were printed whenever record 0 was edited,
  even when other records were reordered as well: the proof ended at exit 1 with L1 and L3 FAIL lines and a reassuring note,
  and said nothing of the reorder (reproduced, `verify_points.py` point 8). The stub label already required `rebuilt == br[1:]`
  (every record but record 0 byte-identical and in order); that condition is now one name, `others_intact`, and gates the
  generic note and the diff too. When it fails, a note says the other record(s) were reordered, edited or dropped as well, that
  this is not the bundled-finalize shape, and that no diff is shown because it would hide the rest. No verdict and no exit
  status changes. `tools/test_methodology_trim.py`: `TestTheFrontierNoteAndDiffAreForTheFrontierAlone`, 3 tests (control:
  record 0 edited alone keeps note and diff; a reorder beside the edit; a stub finalize beside a reorder, still unlabelled and
  with no diff); 216 tests (2 skipped), up from 213; the `trimmer-unit-tests` gate 213 → 216, a tightening. 4 mutants (the
  note back, the diff back, `others_intact` always true, the wrong slice) all killed. A patch release.

### 2026-10-19 · [issue #93] `--reverify` refuses a carriage return or a NUL in a lifted `RECORD_START` (`TRIM_VERSION` 1.8.2)

- **Action:** the maintainer's seventh point. The lift shape for `RECORD_START` excluded only a newline, so a carriage return
  went into the raw string literal that Python reads from the heredoc: the tokenizer reads a CR as a newline, the proof is a
  `SyntaxError`, and bash reports the interpreter's exit 1, the FAIL code (reproduced, `verify_points.py` point 7: `--reverify`
  exit 1 with `SyntaxError: unterminated string literal`). Testing it, a NUL did worse: bash cannot be handed one, and
  `--reverify` itself died with `ValueError: embedded null byte`. The shape is now `[^"\r\n\x00]*`, so both are
  `REVERIFY_NOT_LIFTABLE` at exit 3, by name. `REGEN_PATTERNS` and `STUB_PATTERN` go through `repr()`, which escapes both, and
  the other lifted values have fixed shapes. `tools/test_methodology_trim.py`: `TestReverifyRefusesARecordStartItCannotSplice`,
  3 tests (control; CR; NUL); 213 tests (2 skipped), up from 210; the `trimmer-unit-tests` gate 210 → 213, a tightening. 3
  mutants (the old shape, CR allowed, NUL allowed) all killed. A patch release.

### 2026-10-19 · [issue #93] `--reverify` refuses a frozen proof whose link prefix it cannot honour (`TRIM_VERSION` 1.8.2)

- **Action:** the maintainer's sixth point. `--reverify` lifts the grammar lines of a frozen proof and fills today's template
  with them, but not `PREFIX`, which is a constant of the template (`"../../"`: the writer always puts a shard two directories
  below the root). A proof written for another depth passes as written and, re-derived under `"../../"`, cannot invert a link
  and reads exit 1: a verdict about neither. Reproduced (`docs/planning/pr94-response-evidence/verify_points.py`, point 6): a
  shard one directory down, `PREFIX = "../"`, frozen proof exit 0, `--reverify` exit 1. `lift_grammar` now reads the line and
  refuses (`REVERIFY_NOT_LIFTABLE`, exit 3) when it is missing, appears twice, is not `PREFIX = "..."`, or is not
  `REBASE_PREFIX`, naming both values. All 179 frozen proofs of the contributor's fork carry `"../../"` and still lift.
  `tools/test_methodology_trim.py`: `TestReverifyRefusesAPrefixItCannotHonour`, 4 tests (control: the untouched proof; another
  depth; no line; another form, and two lines); 210 tests (2 skipped), up from 206; the `trimmer-unit-tests` gate 206 → 210, a
  tightening. 3 mutants (any value accepted, a missing line not refused, the form check dropped) all killed. A patch release.

### 2026-10-19 · [issue #93] `HANDOFFS.md`'s stub marker is scoped to the receipt's own fence (`TRIM_VERSION` 1.8.2)

- **Action:** the maintainer's fifth point. The marker was `^status: pending\s*$` searched over the whole record, so a COMPLETE
  receipt with that line anywhere in its record (commentary after the fence, a second fenced block) was read as a stub, and a
  trim commit that also lost data from it was labelled "a recognised stub finalize" at exit 4 instead of failing plainly at
  exit 1. Reproduced (`docs/planning/pr94-response-evidence/verify_points.py`, point 5): a complete record 0 with a stray line,
  its `what_was_done` cut from 34,000 B to 1 B in the trim commit, read exit 4 with "record 0 was a pending stub". The marker
  is now `\A(`{3,}|~{3,})handoff[^\n]*\n(?:(?!\1)[^\n]*\n)*?status: pending[ \t\r]*$` (multiline): the line must be inside
  the fence that opens the record, whose own opening run of backticks or tildes closes it; a lazy line-by-line scan, linear in
  the record (guarded by a test on 400,000 lines). The write-time `FRONTIER_PENDING_STUB` warning keys on the same marker, so
  it is quiet for such a receipt too. What it does not change: a proof frozen by 1.6.0 to 1.8.1 carries the old marker in its
  `STUB_PATTERN` line, and `--reverify` lifts what the proof carries. `tools/test_methodology_trim.py`:
  `TestTheHandoffsStubMarkerIsScopedToItsFence`, 7 tests, and `test_the_proofs_grammar_carries_the_ledgers_stub_pattern` now
  uses real receipts and gains the bare-line case; 206 tests (2 skipped), up from 199; the `trimmer-unit-tests` gate 199 → 206,
  a tightening. 6 mutants (the old marker, the fence-closing guard, the trailing-space and CR tolerance, the four-backtick
  fence, the start anchor, the line-start requirement) all killed. A patch release.

### 2026-10-19 · [issue #93] The generated proof's Python runs isolated, so a module planted in the checked tree does not run (`TRIM_VERSION` 1.8.2)

- **Action:** the maintainer's second requested change. The proof reads the tree it checks, and `python3 -` puts the working
  directory first on its import path, so a `difflib.py` or `subprocess.py` at the repository root ran inside the proof and the
  verdict was still exit 0; `--reverify` runs a proof on a tree someone else handed you. Measured with a planted module that
  writes a marker file and then loads the real one (`docs/planning/pr94-response-evidence/point2_planted_module.py`): under
  1.5.0 a planted `subprocess.py` ran in the frozen proof (so the exposure is older than this pull request: the 1.5.0 template
  imports `subprocess`, not `difflib`); under 1.8.1 both ran, in the frozen proof and in `--reverify`; now neither does. In
  `VERIFY_TEMPLATE` the interpreter line is `python3 -I -` (isolated: no working directory on the path, no `PYTHON*`
  environment); the proof uses the standard library only, and `LIVE`, `SHARD` and `TRIM_SHA` reach it through the process
  environment, which `-I` does not touch. Frozen proofs keep their bytes (and so `python3 -`); `--reverify` renders today's
  template, so it is safe on any shard. `tools/test_methodology_trim.py`: `TestAPlantedModuleDoesNotRunInTheProof`, 3 tests
  (the fixture proved first, by putting the old interpreter line back and watching both planted modules run at exit 0; a proof
  written now; `--reverify` of a proof frozen with the old line); 199 tests (2 skipped), up from 196; the
  `trimmer-unit-tests` gate 196 → 199, a tightening. 3 mutants (plain `python3 -`, `-E`, `-s`) all killed. A patch release.

### 2026-10-19 · [issue #93] Exit 3 is for a ref or object the clone cannot read; a path missing from a readable commit is a FAIL again (`TRIM_VERSION` 1.8.2)

- **Action:** the maintainer's first requested change on the pull request. A trim commit that also `git rm`s the live ledger
  made the generated proof end `verify: cannot read <commit>:HANDOFFS.md -- the proof did not finish; this is not a
  verdict (exit 3)`, where 1.5.0 exited 1: a total loss read as "no verdict". Reproduced on the 1.8.1 tree and on 1.5.0
  (`docs/planning/pr94-response-evidence/point1_removed_ledger.py`). In `VERIFY_TEMPLATE`, `show(ref, path)` now asks three
  questions in order: can the commit be read (`git rev-parse --verify <ref>^{commit}`), can its tree be read and does the
  path appear in it (`git ls-tree`), can the blob be read (`git show`). The first and third failing, or the tree unreadable,
  are `unfinished()` (exit 3, unchanged); the path absent from a readable tree is the new `absent()` (a `FAIL:` line, exit
  1). `readf()` makes the same cut in the working-tree mode: a file that does not exist is `absent()`; a file that is there
  and cannot be read (a directory in its place) stays `unfinished()`. `FRAMEWORK_APPARATUS.md`'s exit-3 sentence is
  qualified the same way. `tools/test_methodology_trim.py`: `TestAPathMissingFromAReadableCommitIsAFail`, 8 tests (the
  fixture proved first; the deleted live ledger at exit 1 for the frozen proof and for `--reverify`; the live ledger and
  the shard missing from the working tree at exit 1; the parent commit, a tree and a blob this clone cannot read at exit
  3), and the existing shard-file test now splits missing (exit 1) from present-and-unreadable (exit 3); 196 tests (2
  skipped), up from 188; the `trimmer-unit-tests` gate 188 → 196, a tightening. 8 mutants (`absent()` at exit 3, without
  its FAIL line, the two missing-path sites back to the abort, `readf` treating every `OSError` as missing, the
  tree-lookup check dropped, an unreadable blob or ref made a FAIL) all killed by the intended test. A patch release.

### 2026-10-17 · [issue #93] An abort before the proof's checks exits 3, "the proof did not finish", not 1, the FAIL code (`TRIM_VERSION` 1.8.1)

- **Action:** closes a gap that a 54-shard `--reverify` sweep of the adopter repository exposed in [issue #93](https://github.com/KJ5HST/methodology/issues/93):
  the generated proof's `show()` ended in `sys.exit("verify: cannot read ...")`, which prints the text and exits 1, the FAIL
  code, so a proof that could not read an artifact from git -- and so had compared nothing -- read as a trim that lost
  something. Seen once in the 54-shard `--reverify` sweep of the adopter repository (`rmsharp/nprcgenekeepr`): a blob fetch
  from the partial clone's promisor remote failed, `docs/archive/SESSION_NOTES-through-2026-09-26-2.md` read exit 1, and the
  re-run read 0. In `VERIFY_TEMPLATE` every abort before the checks -- a `git show` that fails, a live or shard file that
  cannot be read -- now goes through one `unfinished(why)`: the reason to stderr and exit 3, the code the proof's shell head
  already uses when it cannot reach the repository root and the code `--reverify`'s legend gives "the proof did not finish".
  Frozen proofs keep their bytes (exit 1 where they always did); `--reverify` renders today's template, so it reads 3 there.
  Reproduced on that adopter's clone with the promisor remote pointed at a dead path: the frozen proof and `--reverify` under
  1.8.0 both exit 1 with `verify: cannot read 7a55e19^:SESSION_NOTES.md`; under 1.8.1 `--reverify` exits 3 with the same
  reason and no `FAIL:` line. `FRAMEWORK_APPARATUS.md`'s `--reverify` sentence gains the case. `tools/test_methodology_trim.py`:
  `TestAnAbortBeforeTheChecksIsNotAVerdict`, 4 tests on a depth-1 clone of a trimmed repository (the trim commit's parent
  absent: the field case, not a mock): the fixture proved first (the same proof holds where the parent is readable), the
  frozen proof at exit 3 with its reason and neither `FAIL:` nor `OK:`, `--reverify` at exit 3, and a shard file that cannot
  be read as the same abort; 188 tests (2 skipped), up from 184; the `trimmer-unit-tests` gate 184 → 188, a tightening; 6
  mutants (exit 1 restored in `show()`, `unfinished()` at 1 and at 0, `readf()` unguarded, the reason unprinted, its words
  dropped) all killed by the intended test. Measured on that adopter's 54 proofs with the remote alive: every shard reads the
  same code under 1.8.1 as under 1.8.0. A patch release: no verdict on a readable tree changes.

### 2026-10-16 · [issue #93] the proof prints the record-0 diff (`TRIM_VERSION` 1.8.0)

- **Action:** the generated proof, and so `--reverify`, now prints a unified diff of record 0 against the record that
  replaced it whenever the frontier was edited in the trim commit, for the recognised stub finalize (exit 4) and the
  generic edit (exit 1) alike and for nothing else: output, not a verdict, so no exit status changes (issue #93's first
  suggestion). A reader judges in seconds what the proof cannot. `FRAMEWORK_APPARATUS.md`'s timing-rule paragraph names
  the diff. `tools/test_methodology_trim.py`: `TestTheProofPrintsTheRecord0Diff`, 3 tests (the stub finalize at exit 4
  with its diff, the generic frontier edit at exit 1 with its diff, and no diff when a record other than the frontier is
  edited); 184 tests (2 skipped), up from 181; the `trimmer-unit-tests` gate 181 → 184, a tightening. A minor release:
  new proof output, no verdict changes.

### 2026-10-05 · [issue #93] `methodology_trim.py --reverify <shard>` re-derives a frozen proof under today's template, read-only (`TRIM_VERSION` 1.7.0)

- **Action:** answers the third of the three causes in [issue #93](https://github.com/KJ5HST/methodology/issues/93): a
  generated `.verify.sh` is a frozen artifact, so a fix to the template never reaches a proof already written, and an
  adopter holds red proofs of lossless trims with no way to ask what today's template says. `starter-kit/methodology_trim.py`
  gains `--reverify <shard>` (the shard or its `.verify.sh`): it lifts `LIVE`, `SHARD` and the record grammar out of the
  frozen proof, fills the CURRENT `VERIFY_TEMPLATE` through the new `render_verify` (`build_verify` is now a spec-to-values
  wrapper over it, so there is one filler), runs it, and prints the verdict under a banner saying it is a claim about
  today's logic and not about the artifact that was shipped. It writes nothing and leaves the frozen proof alone. The exit
  status is the proof's own (0 holds, 1 a FAIL, 4 a recognised stub finalize) or 3 for a shard it will not re-derive; a
  signal death reads as 3, never as a pass. **The lift is strict**, because the text is spliced into an unquoted shell
  assignment and into Python the proof executes: each of the six required lines (`LIVE`, `SHARD`, `RECORD_KIND`,
  `RECORD_START`, `FENCE_INFO`, `FOOTER_MODE`) must match, whole, the form the template writes; `REGEN_PATTERNS` and
  `STUB_PATTERN` are parsed as literals and never evaluated; paths may not be absolute or contain `..`; anything else is
  refused by name (`REVERIFY_NOT_LIFTABLE`, `REVERIFY_NO_PROOF`, `REVERIFY_SHARD_MISMATCH`, `REVERIFY_CANNOT_RUN`). A proof
  that predates a line gets today's value and the banner says so (`REVERIFY_SUBSTITUTED`): no regenerated fields before
  1.1.2, the stub marker from the ledger table by the live file's basename before 1.6.0. `--reverify` refuses to be
  combined with any flag that writes or selects a ledger. `FRAMEWORK_APPARATUS.md` names the flag in the timing-rule
  paragraph. `tools/test_methodology_trim.py`: `TestReverify`, 27 tests, including four payload tests (a shell payload
  in `LIVE`, a Python payload in `RECORD_START`, an expression in `REGEN_PATTERNS` or `STUB_PATTERN`, a shard file name carrying
  a shell payload), each with a control showing the payload is live when spliced naively, a writes-nothing snapshot, and a
  round trip pinning that what the tool writes is unchanged; 181 tests (2 skipped), up from 154; the `trimmer-unit-tests` gate 154 → 181, a
  tightening. A minor release: a new flag. What it cannot do: it produces a second verdict and changes no frozen proof, so a
  red proof stays a red artifact.

### 2026-10-05 · [issue #93] A bundled stub finalize is named in the proof (exit 4), warned about before the write, and the timing rule is stated once (`TRIM_VERSION` 1.6.0)

- **Action:** fixes the first of the three causes in [issue #93](https://github.com/KJ5HST/methodology/issues/93): a
  close-out commit that also trims always read red, because the session's own newest record goes from a `status: pending`
  claim stub to the full record in the same commit, so its pre-trim bytes exist nowhere afterwards. Three parts, one commit.
  **The proof** (`starter-kit/methodology_trim.py`): `LedgerSpec` gains an optional `stub_marker`; `HANDOFFS.md` declares
  `^status: pending\s*$` (a line, `re.M`) and `CHANGELOG.md` declares none, deliberately — its lifecycle is "a committed
  entry is never edited", so a claim's `(in progress)` entry stays as written when close-out adds its own and is a final
  record, not a stub. The marker travels in the generated proof as `STUB_PATTERN` beside `REGEN_PATTERNS`. A frontier edit
  whose pre-trim record 0 matches it, whose replacement no longer does, with no other failure and every other record
  byte-identical and in order, prints one labelled `FAIL:` (the stub's size, the count of other records) instead of the
  generic L1/L3 pair, a `NOTE:` stating the timing rule, and exits 4; every near-miss keeps exit 1 and the existing BL-27
  note. It is still a FAIL, because BL-27's reason stands: a real loss can have this exact shape. A minor release: a new exit
  status and a new `LedgerSpec` field. **The writer:** `check_stub_frontier` adds two advisory findings (no exit code, the
  write proceeds): `FRONTIER_PENDING_STUB` when record 0 of the live ledger still matches the marker, and
  `FRONTIER_FINALIZE_UNCOMMITTED` when HEAD's record 0 was a stub and the working tree no longer holds it. Both state the
  consequence and the two ways out from one constant, `TRIM_TIMING_RULE`: trim while record 0 is complete, before the claim or
  after the finalize is committed, never in the commit that finalizes it. **The prose:** `FRAMEWORK_APPARATUS.md` (The
  Action Ledger, after the paragraph saying a trim earns its own commit) states the same rule, and the note a bundled
  frontier edit prints no longer calls bundling "this repo's own established practice", which contradicted that prose.
  `tools/test_methodology_trim.py`: `TestVerifyShNamesAStubFinalize` (8), `TestWriteTimeGuardForAStubFinalize` (12) and
  `TestTheTimingRuleIsStatedTheSameEverywhere` (5, one anchor phrase pinned in the constant, the prose, both notes, and the
  retired claim pinned gone); 154 tests (2 skipped), up from 129; the `trimmer-unit-tests` gate 129 → 154, a tightening. A
  proof already written is frozen and does not change.

### 2026-10-05 · [issue #93] The generated `.verify.sh`'s L2 `leaked` clause tests whole lines, not substrings (`TRIM_VERSION` 1.5.1)

- **Action:** fixes the second of the three causes in [issue #93](https://github.com/KJ5HST/methodology/issues/93).
  `starter-kit/methodology_trim.py`: `leaked` in `VERIFY_TEMPLATE` tested `ln in sfront or ln in "".join(sr)`, a substring
  test, so an archived record that merely quoted a front-matter line mid-line read as that line having travelled into the
  shard — a false red on a lossless trim. It now tests membership in the sets of whole lines of the shard's front matter and
  of its records, the `> 24` length filter kept. A patch release (1.5.0 → 1.5.1): no new finding code and no exit-status
  change. `tools/test_methodology_trim.py`: `TestVerifyShLeakedTestsWholeLines`, 5 tests, the clause's first coverage (no
  test named `leaked` existed): the two that quote a line mid-line fail on 1.5.0 and pass now, and the three controls (a
  whole line in the shard's front matter, a whole line in an archived record, a line under the length filter) pass on both.
  129 tests (2 skipped), up from 124; the `trimmer-unit-tests` gate 124 → 129, a tightening. A proof already written is
  frozen and does not change.

### 2026-10-03 · [ad hoc] PR #91: comment to rmsharp that his three approval points were fixed before the merge

- **Action (non-commit):** S39, after its close-out, with the operator's OK on the full text:
  [comment](https://github.com/KJ5HST/methodology/pull/91#issuecomment-5964172772), read back from the API. The S39
  receipt's next step (a) is updated to say so.

### 2026-10-02 · [ad hoc] S39 close-out — PR #91 merged with rmsharp's three points fixed; gate 243 → 261

- **Action:** closes the S39 claim entry (*PR #91: rmsharp's three non-blocking points, then merge (in progress)*).
  `9ac2d4b` on the branch fixed the three (entry above, carried by the merge). **Merge of PR #91** (`e107356`, range
  `1680539..9ac2d4b`): merged locally, `CHANGELOG.md` by union and nothing else touched by both sides, as `git
  merge-tree` predicted; `bin/tests.sh` 261/0 on the merged tree. Every merged commit already has its ledger entry (D8,
  the S38 review fixes, the README line, the approval follow-ups). **Non-commit actions:** the branch pushed to
  `9ac2d4b`; `main` pushed; GitHub reads PR #91 MERGED at `e107356` (2026-10-03T01:30:45Z). No PR comment posted. Gate
  run at `d432865`: `quality_ratchet: 12/12 pass · 0 fail · 0 unmeasured · results 10df8059439f · manifest 5986cf638fb1`.

### 2026-10-02 · [ad hoc] `bin/_manifest.py` states the constraint PR #91 put on it

- **Action:** S39. Its docstring now says why it must stay literal data with one plain assignment per name: every
  checkout from `e107356` on reads it with `bin/_manifest_reader.py` and refuses a manifest that changes a name after
  assigning it. Already enforced by Test 34, whose source is built from this file; the note tells the next editor why.

### 2026-10-02 · [ad hoc] Ratchet: `tests-sh-passed` 243 → 261 after PR #91 (Tests 32 and 34)

- **Action:** S39. Measured on the merged `main` at `e107356`: `quality_ratchet: 12/12 pass · 0 fail · 0 unmeasured ·
  results cb0ac4297fb4 · manifest ae81b96658ec` — `bin/tests.sh` 261/0. Tightening only.

### 2026-10-02 · [ad hoc] PR #91: rmsharp's three non-blocking points, then merge (in progress)

- **Action:** session S39 claimed on `main`. rmsharp approved PR #91 at `befa755` with three non-blocking points;
  each reproduces: a `.` or `.git/hooks/pre-commit` dest passes the path check, a NUL byte in a path passes it, and
  `DISTRIBUTION += …` or `.append(…)` drops rows silently (and a second assignment wins, not the first). Fix on the
  branch, RED first, then merge locally.

### 2026-10-02 · [ad hoc] S38 close-out — PR #91 answered: branch fixed and pushed, description replaced, reply posted

- **Action:** closes the S38 claim entry (*PR #91: answer rmsharp's review (in progress)*). On branch
  `feat/sync-manifest-at-ref`, with their own ledger entries there: `46dec34` merges `main` in, `fa44be6` reads the
  source's manifest as data and refuses rows it cannot install safely (Test 34, 8 checks RED first; 254/0), `befa755`
  names the new helper in the README tree. **Non-commit actions:** the branch pushed to `befa755`; the PR #91
  description replaced; the reply posted ([comment](https://github.com/KJ5HST/methodology/pull/91#issuecomment-5963355104)),
  after the operator read it. Read back: MERGEABLE, CLEAN, 6 files. Gate run on the branch at `befa755`:
  `quality_ratchet: 12/12 pass · 0 fail · 0 unmeasured · results 45f064152691 · manifest ae81b96658ec`.

### 2026-10-02 · [ad hoc] PR #91: answer rmsharp's review (in progress)

- **Action:** session S38 claimed on `main`. rmsharp's three questions on PR #91 (2026-10-02T21:56Z) all reproduce:
  the sync executes the clone's `bin/_manifest.py` (a broken one prints a traceback); a source whose seed label differs
  has its seeds overwritten — an adopter's own `CHANGELOG.md` replaced, exit 0, no `--force`; and the PR shows the
  `context_budget.py` change, now on `main`. Fix on the branch, RED first; the reply is shown to the operator before it
  is posted.

### 2026-10-02 · [ad hoc] PR #91 approval follow-ups: `.git`, `.` and NUL paths refused; a manifest that changes a name it binds is refused

- **Action:** S39, on branch `feat/sync-manifest-at-ref`, fixing the three non-blocking points in rmsharp's approval.
  A src or dest inside `.git` (any case), naming no file (`.`), or holding a NUL byte is refused with the other unsafe
  paths; before, `.git/hooks/pre-commit` would have been written into the adopter's repository, and a NUL byte failed at
  write time with a traceback. Every name the reader uses (`DISTRIBUTION`, `SEED_FORMAT_MARKERS`, the label strings
  rows resolve) must be bound once by one plain assignment and never changed: `+=`, `.append(...)`, `del`, a second
  assignment or a rebound `SEED` is refused, naming the lines, where it used to be skipped silently (rows lost, or the
  last assignment read). Refused rows print as `repr`, so a NUL never reaches the terminal raw. Test 34 grows 8 → 15
  checks, the 7 new ones RED first. `bin/tests.sh` 261/0.

### 2026-10-02 · [ad hoc] README repo tree names `bin/_manifest_reader.py`

- **Action:** S38, on branch `feat/sync-manifest-at-ref`. One line under `bin/` for the helper the PR #91 fix added.
  Swept every page that describes `--source=github` (README, BOOTSTRAP, T1, T8): none says the source's manifest is
  executed, so nothing else went stale.

### 2026-10-02 · [ad hoc] PR #91 review: the source's manifest is read as data, and rows it cannot install safely are refused

- **Action:** S38, on branch `feat/sync-manifest-at-ref`, answering rmsharp's review. New `bin/_manifest_reader.py`
  parses the clone's `bin/_manifest.py` with `ast` instead of executing it, so nothing from the clone runs during a
  sync or a status run, and an unreadable manifest is a one-line `error:` naming the source rather than a traceback.
  Every row is checked before anything is written: a disposition other than this checkout's `tracked`/`seed`, or a
  src/dest that is absolute or climbs with `..`, refuses the run and names the rows. Before this, a source with a
  different seed label had its seeds written like tracked files: an adopter's own `CHANGELOG.md` was overwritten,
  exit 0, no `--force`. `bin/status` had the mirror case, reading an unknown label as a seed and hiding drift. New Test
  34 (8 checks, all RED against the branch's previous scripts). The Test 26 fixture copies the new helper with the
  scripts. `bin/tests.sh` 254/0 after merging `main` (246 before this fix); live `--source=github` sync and status exit 0.

### 2026-10-01 · [ad hoc] Phase 3 D8 — `bin/sync`/`bin/status --source=github` use the source's own manifest (PR, for review)

- **Action:** S32, on branch `feat/sync-manifest-at-ref` (not `main`: it changes #87's premise, so rmsharp reviews it
  first, as asked on PR #83). In github mode both scripts load the clone's `bin/_manifest.py` and iterate it, so the
  file list and contents come from one ref; rows only this checkout's manifest has are named in a note and skipped,
  where the scripts used to refuse the whole run. `absent_sources` now checks the source against its own manifest
  (Test 28's case — the source lacks a file it lists — still refuses, same wording). New Test 32 (3 checks), RED
  against `main`'s scripts (all 3 fail, exit 1). `bin/tests.sh` 240/0 on the branch.
### 2026-10-01 · [ad hoc] S37 close-out — dashboard 2.11.3

- **Action:** closes the S37 claim entry. Gate run at `dbde928` (the tightened manifest): `quality_ratchet: 12/12 pass · 0 fail · 0 unmeasured · results 53f8c99b071f · manifest ae81b96658ec`.

### 2026-10-01 · [ad hoc] Ratchet: `dashboard-unit-tests` 226 → 229; the oversight scanner copy refreshed to 2.11.3

- **Action:** S37. Measured at `569024b`: `quality_ratchet: 12/12 pass · 0 fail · 0 unmeasured · results 8301a4d20729 ·
  manifest 586e28794faa`; tightened. **Non-repo action:** the oversight root's `methodology_dashboard.py` (refreshed to
  2.11.1 in S28, stale again after 2.11.2/2.11.3) replaced by a one-file copy of the 2.11.3 twin; recorded in the
  oversight `CHANGELOG.md`.

### 2026-10-01 · [ad hoc] Dashboard 2.11.3 — dotfile names in `CONFIG_EXTS` are matched by name

- **Action:** S37. `categorize_file` now also matches a file's whole lowercased name against `CONFIG_EXTS`, so
  `.gitignore`, `.editorconfig`, `.eslintrc` and `.prettierrc` read as config, not other; an unlisted dotfile is still
  other and suffix matching is unchanged. New `TestDotfileConfigCategory` (3 tests; the listed-dotfiles one RED before
  the fix). Both twins byte-identical, `DASHBOARD_VERSION` 2.11.2 → 2.11.3, unit suite 226 → 229. Display only.

### 2026-10-01 · [ad hoc] Dashboard: dotfile config names are categorized as config (in progress)

- **Action:** session S37 claimed on `main`. The S30 finding: `CONFIG_EXTS` lists `.gitignore`, `.editorconfig`,
  `.eslintrc`, `.prettierrc`, but `Path.suffix` is empty for a dotfile, so none of them ever matched and every such
  file read as `other`. Display-only (the Config row's counts); no score or risk reads the category. RED first.

### 2026-10-01 · [ad hoc] S36 close-out — v4.1 released

- **Action:** closes the S36 claim entry (*Release v4.1 … (in progress)*).

### 2026-10-01 · [ad hoc] v4.1 tagged and released

- **Action (non-commit):** annotated tag `v4.1` at `1e018d1`, pushed with `main`; [GitHub Release
  v4.1](https://github.com/KJ5HST/methodology/releases/tag/v4.1) published 2026-10-02T00:19Z, read back as Latest. Gate
  run at the tagged commit: `quality_ratchet: 12/12 pass · 0 fail · 0 unmeasured · results 124cd2ec8786 · manifest
  586e28794faa`. The release: [`CLAUDE.md` §Versioning](CLAUDE.md#versioning) v4.1.

### 2026-10-01 · [ad hoc] v4.1 release documentation — `CLAUDE.md` §Versioning and README What's New

- **Action:** S36. `CLAUDE.md` *Current version* v4.0 → v4.1 and the v4.1 §Versioning entry; `README.md` What's New in
  v4.1, with the adopter note (an existing `.gitattributes` is left alone — Step 10 gives the lines) and D8 named as
  not yet released. `CLAUDE.md` 46,280 → 49,722 B under its 59,168 B ceiling; `check-links` OK. The release itself:
  [`CLAUDE.md` §Versioning](CLAUDE.md#versioning) v4.1 (pointer, not re-narrated).

### 2026-10-01 · [ad hoc] Release v4.1 — the parallel-sessions plan shipped (in progress)

- **Action:** session S36 claimed on `main` (trunk; the concurrent lines used 35). Phase 6 of the parallel-sessions
  plan: README What's New and `CLAUDE.md` §Versioning for v4.1, tag, GitHub Release. D8 (PR #91) is not in it —
  still awaiting rmsharp's review.

### 2026-10-01 · [ad hoc] S34 close-out — Phase 5 done: Shape B measured, its one defect fixed

- **Action:** closes the S34 claim entry (*Parallel-sessions plan Phase 5 … (in progress)*). **Shape B, measured:** two
  concurrent sessions (S35-alpha, S35-beta) in linked worktrees, each claimed, delivered and closed out (3 commits
  each), all hooks passed first try, no `--no-verify`; the suite lock serialised their gate runs (alpha waited 2m11s;
  ~2m10s per run). Merge 1 (`93a9e0e`): exit 0 — `main` had not moved. Merge 2 (`ed38798`): exit 1, **only
  `HANDOFFS.md`** conflicted; `CHANGELOG.md` union-merged with 0 markers; the `--diff3` recipe gave three whole
  receipts; `check-ledger --all` OK. Receipts owed for the merge: one (this one); none per merged commit. GitHub's
  merge was not used (PR #90 measured it ignores the driver). **The one defect** (both lines red on
  `check-handoff-all`, the merging session's early claim) is fixed in `3c9513a`. Gate run at `40747c1`:
  `quality_ratchet: 12/12 pass · 0 fail · 0 unmeasured · results 124cd2ec8786 · manifest 586e28794faa`.

### 2026-10-01 · [ad hoc] Ratchet: `tests-sh-passed` 237 → 243 after Test 33

- **Action:** S34. Measured on the merged `main` at `3c9513a`: `quality_ratchet: 12/12 pass · 0 fail · 0 unmeasured ·
  results 1b440dfb3fd4 · manifest 01be7a18f6cb` — `bin/tests.sh` 243/0. Tightening only.

### 2026-10-01 · [ad hoc] Phase 5 finding fixed — `check-handoff` accepts one live pending receipt per line of sessions

- **Action:** S34. The Shape B dogfood's one real defect, found independently by both concurrent sessions: the
  merging session's pending claim (S34, committed before the lines were cut) sat below each line's newer receipt, and
  `--allow-pending` excused only the newest block, so both branches' gate runs read 9/12 (`check-handoff-all` + Test
  25) through no fault of their content. Neither session edited S34's record. Fix: a pending receipt is accepted when
  it is the newest of its OWN line (bare `S<N>` = trunk, `S<N>-<seq>` = line `<seq>`); a stub superseded within its own
  line, and the newest receipt overall without `--allow-pending`, are still refused. RED: the old checker failed the
  merged ledger (10 findings on S34) and 3 of Test 33's 6 fixtures; GREEN 6/6; an accept-all-pending mutant fails
  the 3 guards. The procedural alternative (claim only after the lines are cut) was rejected: real concurrent sessions
  start in any order. `starter-kit/HANDOFFS.md` states the rule in one sentence.

### 2026-10-01 · [ad hoc] S35-alpha close-out — T5 FM #29 corollary done; gate 9/12, every fail traced to S34's inherited pending receipt

- **Action:** closes the S35-alpha claim entry (*Shape B dogfood (alpha) — T5 gains a failure mode #29 example (in
  progress)*); the deliverable is `86a1bd5`. Gate run at `86a1bd5`, under the shared suite lock (waited 20:00:20 →
  20:02:31 behind S35-beta; ran 2m11s): `quality_ratchet: 9/12 pass · 3 fail · 0 unmeasured · results bec96d9f8290 ·
  manifest 01be7a18f6cb`. **All three fails have one cause, and it is a Shape B finding, not a defect in this
  branch's content:** S34's `status: pending` receipt was committed on `main` (`92f773e`) *before* both branches were
  cut, so once this branch prepends its own receipt, S34's is no longer the newest block — and `--allow-pending`
  exempts only block 0 (`bin/check-handoff:228`). That fails `check-handoff-all` (1) and two `bin/tests.sh` Test 25
  assertions (presence control; the merged-sequence negative), giving 235/237 passed, 2 failed — each reproduced by
  hand against this file, all 10 checker findings on S34's block. The base file passes `--all --allow-pending`. S34's
  receipt is another session's record and was not edited; the merging session's own close-out clears it.

### 2026-10-01 · [ad hoc] Shape B dogfood (alpha) — T5 Step 4 gains a failure mode #29 corollary: many agents in one working tree

- **Action:** S35-alpha. `docs/tutorials/T5_cautionary.md` Step 4 gains one corollary after the capability-tiered
  one: who touches a deliverable is FM #26's question, *where* they write is FM #29's. The worked case is an
  unnamed adopter's six adversarial-verify lenses in one tree, one mutating source while another's test run was in
  flight, and the follow-up ruling (read-only lenses; every discriminating mutation made serially by one writer).
  Links to the runner's FM table, `SAFEGUARDS.md` §Blast Radius Limits and `ITERATIVE_METHODOLOGY.md` §Parallel
  Actors; all verified to resolve
  (T5 is canonical-only, outside `bin/check-links`' distributed set — checked separately).

### 2026-10-01 · [ad hoc] Shape B dogfood (alpha) — T5 gains a failure mode #29 example (in progress)

- **Action:** session S35-alpha claimed on branch `s35-alpha` (parallel-sessions plan Phase 5, concurrent with S35-beta): one T5 corollary for failure mode #29.
### 2026-10-01 · [ad hoc] S35-beta close-out — the session-notes bullet landed; the merging session's early claim reddens every line

- **Action:** closes the S35-beta claim entry (*Shape B dogfood (beta) — §Parallel Actors says where session notes go
  under Shape B (in progress)*): claim `c5df4c6`, deliverable `be36fbd`. Gate, run once under the shared suite lock:
  `quality_ratchet: 9/12 pass · 3 fail · 0 unmeasured · results bec96d9f8290 · manifest 01be7a18f6cb`. **All three
  fails have one cause, not this line's:** S34 committed its pending claim on `main` (`92f773e`) *before* the lines
  were cut, so each line inherits that stub, and the moment a line prepends its own claim, S34's block becomes an
  *older* pending receipt, which `--all --allow-pending` rejects (the exemption is newest-only,
  `bin/check-handoff:228`). That is `check-handoff-all` (1) plus `bin/tests.sh` Test 25's two live-ledger assertions
  (`:669`, `:697`: 235/237). Proven by counterfactual: the same ledger minus S34's block passes. No concurrent line
  can be ratchet-green until the merging session's receipt is complete, and `check-handoff --all` at close-out fails
  on S34's block alone (10 errors, none this line's). Left for the merging session and the operator; S34's receipt is
  not this line's to edit.

### 2026-10-01 · [ad hoc] Shape B dogfood (beta) — §Parallel Actors: session notes are rewritten, not merged

- **Action:** `ITERATIVE_METHODOLOGY.md` §Parallel Actors gains the Shape B bullet **Session notes are rewritten, not
  merged** (after **The ledgers merge.**, which already carries D15's `.quality-gates.json` half): `SESSION_NOTES.md` is
  branch-local transient state, each line keeps its own, and the integrating session rewrites it at its Phase 3D
  close-out. D15 cited `starter-kit/SESSION_NOTES.md`; the bullet cites the seed by role instead, because the flight
  manual ships to adopters at `docs/methodology/` (`bin/_manifest.py:57`), where no `starter-kit/` exists, and the file
  has no `starter-kit/` reference anywhere. +295 B; still one Read (637 lines); `bin/check-links` OK (116).

### 2026-10-01 · [ad hoc] Shape B dogfood (beta) — §Parallel Actors says where session notes go under Shape B (in progress)

- **Action:** session S35-beta claimed on branch `s35-beta` (parallel-sessions plan Phase 5, concurrent with S35-alpha): D15's session-notes sentence in §Parallel Actors.

### 2026-10-01 · [ad hoc] Parallel-sessions plan Phase 5 — the Shape B dogfood: two concurrent sessions and one merge (in progress)

- **Action:** session S34 claimed on `main` as the merging session. Two concurrent sessions, `S35-alpha` and
  `S35-beta`, run in linked worktrees on branches `s35-alpha` / `s35-beta`, each with one doc-only deliverable and a
  full close-out; S34 merges both locally and measures the result. Also: S33's receipt cited `README.md:211`; the rows
  are at `:209` and `:221` — corrected there.

### 2026-10-01 · [ad hoc] S33 close-out — Phase 4 done; the Shape A dogfood measured

- **Action:** closes the S33 claim entry (*Parallel-sessions plan Phase 4 … (in progress)*). **Shape A, measured
  (the plan's Phase 5 asks for these counts):** 4 worker units, each a read-only agent (no Edit/Write tool) returning
  exact edits + the claims it relied on, dispatched in parallel; 1 lead unit (the shared README/CLAUDE.md, gate f);
  2 sweep finds the plan's file list missed. Worker claims re-derived by the lead: all load-bearing ones; found
  wrong: **0**; pre-existing defects a worker surfaced: **1** (BOOTSTRAP's "only hook" vs the ratchet). Integration:
  one unit per checkpoint commit, `check-links` after each; no worker wrote a byte. Workers spent ~47–52k tokens each
  in their own contexts; each report cost the lead ~2–3k. Gate run at `9b0a760`: `quality_ratchet: 12/12 pass · 0
  fail · 0 unmeasured · results df965ece841e · manifest 01be7a18f6cb`.

### 2026-10-01 · [ad hoc] Phase 4 sweep — the third campaign template and the research workstream's race example

- **Action:** S33, the plan's Learning #10 whole-corpus sweep for *sub-agent / worktree / parallel*. Two sites the plan's
  file list missed: `workstreams/INHERITED_CODEBASE_FAMILIARIZATION_CAMPAIGN.md` has the same Sub-Agent Dispatch
  section as the two U2 updated — it gets the same one-writer sentence (lead-written, in that file's link style);
  `RESEARCH_DOCUMENTATION_WORKSTREAM.md:121`'s parallel-download race is named as failure mode #29. The rest of the
  hits (read-only research fan-out, the permission-asymmetry pattern) already agree with the rule.

### 2026-10-01 · [ad hoc] Phase 4 U1 — HOW_TO_USE §Multi-Agent Teams names the two shapes and the one-writer rule

- **Action:** S33. Worker-drafted, lead-integrated: the section states Shape A and Shape B, that each concurrent
  session runs on its own branch or worktree, that a working tree has one writer, and points to §Parallel Actors for
  the contract; every existing true line kept. Claims re-derived: 0 wrong.

### 2026-10-01 · [ad hoc] Phase 4 U2 — both campaign templates cite the one-writer rule in their sub-agent dispatch

- **Action:** S33. Worker-drafted, lead-integrated: `workstreams/TEMPLATE_CAMPAIGN.md` gains a **One writer** paragraph
  OUTSIDE its bracketed placeholder (an adopter's fill-in would erase it inside); `RESEARCH_EXHAUSTIVE_VERIFICATION_
  CAMPAIGN.md` closes *When to fan out* with it. Each cites failure mode #29 and §Parallel Actors in that file's own
  link style. Claims re-derived: 0 wrong.

### 2026-10-01 · [ad hoc] Phase 4 U3 — RECOMMENDED_SKILLS names the illustrative Claude Code mechanism for worker isolation

- **Action:** S33. Worker-drafted, lead-integrated: after the capability-tiered paragraph, *Shape A fan-out — worker
  isolation* — `Agent` `isolation: "worktree"`; read-only agent types make return-content mechanical (a shell tool
  stays an instruction — the worker's own caveat, kept: the read-only type used in this very fan-out has Bash);
  the return-content fallback when worktree isolation is refused. Brand names stay confined to this file. Harness
  claims re-derived by the lead from this session's own tool definitions: 0 wrong.

### 2026-10-01 · [ad hoc] Phase 4 U4 — BOOTSTRAP Step 10 gives existing-`.gitattributes` adopters the three union lines

- **Action:** S33. Worker-drafted (read-only, returned content), lead-reviewed and integrated: a *Ledger merge driver*
  paragraph — sync never overwrites a SEED, so a project that already had `.gitattributes` appends the three lines
  itself; `HANDOFFS.md` excluded; GitHub's merge ignores the driver, merge locally. Worker claims re-derived by the lead
  (`bin/sync:234` never-overwrite, the seed on `origin/main`, anchor uniqueness): 0 wrong. The worker flagged a
  pre-existing contradiction, fixed here by the lead: `:325` "the one hook" and `:345` "the only hook it ships" vs
  `:327` "the second hook" (the ratchet, since v3.8).

### 2026-10-01 · [ad hoc] Phase 4, lead's unit (U5) — `README.md` tree and `CLAUDE.md` tables name the new seed and checker

- **Action:** S33. The shared files a worker may not touch (contract gate f), written by the lead: `README.md`'s
  repository tree gains `starter-kit/gitattributes` and `bin/check-ledger`; `CLAUDE.md`'s starter-kit table gains the
  seed row and its Tools table a row for the three canonical-only checkers (`check-handoff`, `check-ledger`,
  `check-learnings`) — Learning #10's sweep for the Phase 1 artifacts. `CLAUDE.md` 45,842 → 46,280 B.

### 2026-10-01 · [ad hoc] Parallel-sessions plan Phase 4 — the docs sweep, run as a Shape A fan-out (in progress)

- **Action:** session S33 claimed on `main`: Phase 4 of `docs/planning/parallel-sessions-plan.md` per §8A, executed as
  the Shape A dogfood — read-only workers each draft one unit and return content; the lead integrates one unit per
  checkpoint and owns the shared files (`README.md`, `CLAUDE.md`). Measured: units, worker claims re-derived, claims
  found wrong. D11 is not in this phase (deferred).

### 2026-10-01 · [ad hoc] S32 close-out — Phase 3: D9 on `main`, D8 in PR #91

- **Action:** closes the S32 claim entry (*Parallel-sessions plan Phase 3 … (in progress)*). Gate run at `9565c45`:
  `quality_ratchet: 12/12 pass · 0 fail · 0 unmeasured · results df965ece841e · manifest 01be7a18f6cb`.

### 2026-10-01 · [ad hoc] Ratchet: `context-budget-unit-tests` 145 → 148 after D9; PR #91 opened for D8

- **Action:** S32. Measured at `5ff62ea`: `quality_ratchet: 12/12 pass · 0 fail · 0 unmeasured · results fd8305354596 ·
  manifest 312cd7c405c8`; the three worktree tests raise the budget suite to 148 — tightened. **PR opened (non-commit
  action):** [PR #91](https://github.com/KJ5HST/methodology/pull/91), `feat/sync-manifest-at-ref` → `main`, D8 for
  rmsharp's review; not merged.

### 2026-10-01 · [ad hoc] Phase 3 D9 — `context_budget.py --calibrate` works from a linked worktree (1.3.1)

- **Action:** S32. New `transcript_dir(root)` keys the transcript directory on the MAIN checkout (the parent of git's
  common directory; `--path-format=absolute`, with a relative fallback for git < 2.31; the root itself outside a repo
  or for a submodule's common dir), and `calibrate()` uses it — it had derived the slug from the worktree's own path,
  so a linked worktree, the isolation unit the plan recommends, reported `no transcripts at …`. RED first, by
  behaviour: a fixture repo + worktree + temporary `HOME` with one transcript under the main slug; the old tool said
  "no transcripts". `TestFitGateEndToEnd.setUp` now asks the tool for the directory. `VERSION` 1.3.0 → 1.3.1; unit
  suite 145 → 148; `--selftest` OK.

### 2026-10-01 · [ad hoc] Parallel-sessions plan Phase 3 — worktree-aware `--calibrate`; manifest-at-ref as a PR (in progress)

- **Action:** session S32 claimed on `main`. D9: `context_budget.py --calibrate` finds the main checkout's transcripts
  from a linked worktree, RED first. D8 (`bin/sync --source=github` iterates the clone's manifest) changes rmsharp's
  Test 28, so it goes up as a PR for his review, not onto `main`. Also: S31's receipt cited `.context-budget.json:51`
  for a note at `:52` — corrected there.

### 2026-10-01 · [ad hoc] S31 close-out — Phase 2 of the parallel-sessions plan done

- **Action:** closes the S31 claim entry (*Parallel-sessions plan Phase 2 — the prose … (in progress)*). Gate run at
  `428c452`: `quality_ratchet: 12/12 pass · 0 fail · 0 unmeasured · results f5b44d3e26a1 · manifest 312cd7c405c8`.

### 2026-10-01 · [ad hoc] `bin/check-learnings` reports the highest Learning number, not the row count

- **Action:** S31. Its OK line printed `contiguous 1..<row count>`, which reads "1..16" for a table that runs to #17
  (16 rows, #14 reserved) — noticed when Learning #17 landed. Now `max(valid)`. Output only; no check changed.

### 2026-10-01 · [ad hoc] Phase 2, checkpoint 3 — the tutorials say 29 failure modes

- **Action:** S31. `docs/tutorials/README.md`, `T2_first_session.md`, `T5_cautionary.md` (three places) and
  `TUTORIAL_TEMPLATE.md`: "28 failure modes" → 29, following FM #29's append. Canonical-only files.

### 2026-10-01 · [ad hoc] Phase 2, checkpoint 2 — sequence tags and the merge rule in the `HANDOFFS.md` seed; Learning #17; the count is 29

- **Action:** S31. `starter-kit/HANDOFFS.md`: a *Concurrent sequences* paragraph — each repository's `main` keeps bare
  `S<N>`, other branches tag `S<N>-<seq>` (rmsharp's wording); the keep-both `git merge-file --union --diff3` recipe;
  a merge is one action with one receipt that scores the merged line's last receipt and owes no per-commit
  `reconciled` receipt. `starter-kit/FRAMEWORK_LEARNINGS.md`: Learning #17 (*many hands, one closer; one writer per
  tree*) — `bin/check-learnings` OK, 16 rows (#14 reserved). Live failure-mode counts 28 → 29: `CLAUDE.md` (the
  count and *#29 in v4.1*), `README.md` (the feature list). Release narration and Learning #15's historical "26 of 28"
  left as written. The tutorials' four claims follow in the next commit (the 5-file cap).

### 2026-10-01 · [ad hoc] Phase 2, checkpoint 1 — §Parallel Actors, FM #29 *Shared-state interference*, the one-writer rule

- **Action:** S31. `ITERATIVE_METHODOLOGY.md`: new `## Parallel Actors` (Shape A's contract = slice gates a–d + (e) one
  closer, (f) disjoint write scopes, (g) serial integration; Shape B's identity, ledger merge, one-receipt merge and
  cross-line scoring; the capability-tier elaboration moved from the runner; an honest ceiling), a Principle 9
  paragraph (*many hands, one closer*), a Phase 1 step-4 `--merges` clause, a Mechanical Gates pointer.
  `starter-kit/SESSION_RUNNER.md`: FM #29 appended (1–28 byte-unchanged) + its Degradation row, the step-6 `--merges`
  line, the merge-is-one-action sentence, the one-writer pointer, a task-map row — paid by reduction (capability-tiered
  paragraph compressed to its gate statement, reconcile and session-notes paragraphs tightened): 53,229 → 52,839 B.
  `starter-kit/SAFEGUARDS.md`: the one-writer Blast Radius row, paid by reduction: 17,129 → 16,965 B. **Measured, not
  estimated:** an intermediate draft the density estimate called in-ceiling read 25,034.5 tokens as a pair — over the
  25,000 read cap; the shipped pair reads 24,844.5 (HEAD's was 24,942.5), runner 18,799.5 / 18,900 and SAFEGUARDS
  6,046.4 / 6,100 by doubled reads, densities recorded in `.context-budget.json`. Flight manual 20,533.5 → 22,772.5
  tokens (one read).

### 2026-10-01 · [ad hoc] Parallel-sessions plan Phase 2 — the prose: Parallel Actors, one writer per tree, FM #29 (in progress)

- **Action:** session S31 claimed on `main`: Phase 2 of `docs/planning/parallel-sessions-plan.md` per §8A — the flight
  manual's `## Parallel Actors` (the a–g contract) and Principle 9 paragraph, the runner's pointers, D6 and FM #29
  *Shared-state interference* (paid by reduction), the SAFEGUARDS one-writer row, the `HANDOFFS.md` identity and
  merge paragraphs, Learning #17, and every live count claim. Budgets measured before writing: flight manual 20,534
  tokens (one-read cap 25,000), runner 42 tokens of headroom, SAFEGUARDS 17.

### 2026-10-01 · [ad hoc] S30 close-out — Phase 1 of the parallel-sessions plan done

- **Action:** closes the S30 claim entry (*Parallel-sessions plan Phase 1 — ledger merge mechanics (in progress)*).
  Gate run at `5ea14d1` (the tightened manifest): `quality_ratchet: 12/12 pass · 0 fail · 0 unmeasured · results
  f5b44d3e26a1 · manifest 312cd7c405c8`.

### 2026-10-01 · [ad hoc] Ratchet: `tests-sh-passed` 215 → 237 after Phase 1

- **Action:** S30. Measured at `e4aa45f`: `quality_ratchet: 12/12 pass · 0 fail · 0 unmeasured · results b1e984497caa ·
  manifest 12c131faffed` — `bin/tests.sh` 237/0 (Tests 30 and 31 add 22). Tightening only.

### 2026-10-01 · [ad hoc] Phase 1 Layer B — `bin/check-ledger`, and `check-handoff` stops passing a fused receipt

- **Action:** S30. New canonical-only `bin/check-ledger` (CHANGELOG.md counterpart of `check-handoff`): no conflict
  marker, every `###` heading `YYYY-MM-DD · ` + exactly one source tag right after the date (tags in inline code
  ignored), no duplicate heading, no orphaned text, no seed sentinel once entries exist; date order and union's lost
  blank line deliberately accepted. Declared as a gate, `check-ledger --all` max 0 (an addition). **`bin/check-handoff`
  fix:** `parse_block` kept the last value of a repeated key, so two receipts fused by a union merge passed `--all` as
  one clean receipt — found by Layer A's RED control, contradicting the assumption in rmsharp's #83 review that the
  checker would catch it; a repeated key is now a finding. `bin/tests.sh`: Test 30 gains that assertion (RED against
  the old checker), Test 31 has 14 fixtures; three `check-ledger` mutants each killed, a fourth exposed a footer branch
  that could never change an outcome — removed. Both checkers clean on this repo (28 receipts; live ledger + shard).

### 2026-10-01 · [ad hoc] Measured: GitHub's merge does not apply `merge=union` — probe PR #90, closed unmerged

- **Action (non-commit, then this commit):** S30, the plan's Phase 1 verification item. Two scratch branches off `main`
  (`scratch/union-base`, `scratch/union-head`), each prepending one `CHANGELOG.md` entry at the same anchor, merge
  clean locally under the new `.gitattributes`; [PR #90](https://github.com/KJ5HST/methodology/pull/90) between them
  read **CONFLICTING** (`mergeStateStatus` DIRTY). So GitHub's server-side merge ignores the driver; the documented
  path is the plan's fallback — merge locally, where the driver applies, then push. PR #90 closed unmerged, both
  branches deleted (local and remote). The seed and this repo's `.gitattributes` now say so in their comment.

### 2026-10-01 · [ad hoc] Phase 1 Layer A, checkpoint 2 — the dashboard accounts for the new `.gitattributes` seed (2.11.2)

- **Action:** S30. Adding a distributed file tripped three of the dashboard's structural tests, as Learning #12
  intends: every adopter-root dest must be scored or exempt, and the installed-file tuple must match the manifest.
  `.gitattributes` joins `FRAMEWORK_INSTALLED_SOURCE` with its own signature set, `CONFIG_FILES` (name-matched — a
  dotfile's `Path.suffix` is empty), and the test's `CHECKLIST_EXEMPT` with its reason (merge configuration says
  nothing about session discipline; the advisory is deferred, plan §8A item 11). `DASHBOARD_VERSION` 2.11.1 → 2.11.2,
  both twins byte-identical; unit suite 226 OK. **Found, not changed:** `.gitignore` / `.editorconfig` / `.eslintrc`
  / `.prettierrc` in `CONFIG_EXTS` can never match for the same reason — fixing it would re-categorize every
  scanned repo's dotfiles, a separate change.

### 2026-10-01 · [ad hoc] Phase 1 Layer A — the `.gitattributes` seed merges `CHANGELOG.md` by union; `HANDOFFS.md` stays visible

- **Action:** S30. New `starter-kit/gitattributes` (SEED → `.gitattributes`; `bin/_manifest.py` 29 → 30) and this
  repo's own `.gitattributes`: `merge=union` for `CHANGELOG.md`, `dashboard_history.jsonl`,
  `.context-budget-history.jsonl` — not `HANDOFFS.md`, whose keep-both recipe the seed carries in a comment.
  `bin/tests.sh` Test 30 (7 checks): a two-branch merge conflicts in `HANDOFFS.md` only, `CHANGELOG.md` auto-merges
  whole, the recipe yields three whole receipts; a RED control shows union fusing two receipts into one block at
  exit 0; the real trimmer against a prepend merges clean with nothing archived returning; sync installs the seed and
  never overwrites an adopter's copy. RED: with no seed in the starter-kit, 5 of the 7 fail. **Found:** the fused
  block passes `bin/check-handoff --all` (`parse_block` keeps the last of a repeated key) — fixed in Layer B.

### 2026-10-01 · [ad hoc] Parallel-sessions plan Phase 1 — ledger merge mechanics (in progress)

- **Action:** session S30 claimed on `main`: Phase 1 of `docs/planning/parallel-sessions-plan.md` as §8A amends it.
  Layer A: `.gitattributes` + `starter-kit/gitattributes` seed (three `merge=union` lines, not `HANDOFFS.md`),
  `bin/_manifest.py` 29 → 30, two-branch merge and trim-against-prepend tests, RED first. Layer B: `bin/check-ledger`
  and its gate. In-phase: whether GitHub's merge honours `merge=union`, measured on a scratch PR.

### 2026-10-01 · [ad hoc] S29 close-out — the never-edited gate receipt completed

- **Action:** closes the S29 claim entry (*The ledger gate refuses an edit to a committed entry (in progress)*). Gate
  run at `106f22b`: `quality_ratchet: 11/11 pass · 0 fail · 0 unmeasured · results 30d2a763be2b · manifest
  58b9c63d75da` (`pre-commit-selftest` now runs 17 checks).

### 2026-10-01 · [ad hoc] `.githooks/pre-commit` refuses an edit to a committed `CHANGELOG.md` entry

- **Action:** S29. With the ledger co-staged, the hook now compares the staged ledger with HEAD's entry by entry (a
  `###` heading to the next `#`/`##`/`###` heading or `---` rule, outside fences, trailing blanks ignored) and refuses
  a committed entry whose heading or body changed, or one that disappeared — unless the commit stages a
  `docs/archive/` shard (a trim). Needs python3; skipped without it. `--selftest` 10 → 17 checks, two mutants of
  the check each killed by it. **RED first by replay** of real commits on their parents: under the old hook S26's
  `746c17a` and `d1c1154` passed; under the new one both are refused and the trim `e010fdf`, the release docs, the
  backfill and every S26–S29 claim and close-out pass. Sweep of all 119 ledger-touching commits since v3.7: 71 pass
  (every rmsharp #84–#88 commit among them), 48 refused — each an append to an existing entry under the pre-#84
  practice, three spot-checked by diff. `FRAMEWORK_APPARATUS.md` *Lifecycle* names the hook.

### 2026-10-01 · [ad hoc] The ledger gate refuses an edit to a committed entry (in progress)

- **Action:** session S29 claimed on `main`. `FRAMEWORK_APPARATUS.md` §The Action Ledger, *Lifecycle*, says a committed
  entry is never edited, and nothing enforces it: S26 broke it twice (`746c17a`, `d1c1154`) with every gate green.
  Deliverable: `.githooks/pre-commit` refuses a staged `CHANGELOG.md` that changes or drops a committed entry, except
  a drop that stages an archive shard (the trimmer's commit); RED first by replaying those two commits; selftest cases.
  Also in this commit: S28's receipt cited the archive pointer at `CHANGELOG.md:36`; it is at `:39` — corrected there.

### 2026-10-01 · [ad hoc] S28 close-out — housekeeping done; branches deleted, PR #83 notified, oversight scanner refreshed

- **Action:** closes the S28 claim entry (*Housekeeping … (in progress)*). Non-commit actions this session: merged
  branches `fix/context-budget-fit-skip` and `docs/parallel-sessions-plan` deleted locally and on GitHub, and the stale
  remote `read-set-budgets` (PR #80, merged) deleted — each verified an ancestor of `main` first; a notice of the
  §8A decisions posted on [PR #83](https://github.com/KJ5HST/methodology/pull/83#issuecomment-5942319472), asking
  rmsharp's view on D8 before Phase 3 changes his Test 28; the oversight root's `methodology_dashboard.py` copied
  2.6.1 → 2.11.1 (recorded in the oversight `CHANGELOG.md`). Left for the operator, untouched: two local-only
  unmerged branches, `docs/operator-gated-review-plan` (a 2026-07-31 DRAFT plan awaiting ratification) and
  `experimental/pocock-audit` (17 commits, May). Gate run at `3e857aa`: `quality_ratchet: 11/11 pass · 0 fail ·
  0 unmeasured · results 30d2a763be2b · manifest 58b9c63d75da`.

### 2026-10-01 · [ad hoc] `CLAUDE.md` density re-measured; `.context-budget-history.jsonl` ruled tracked

- **Action:** S28. `.context-budget.json`: `CLAUDE.md` `bytes_per_token` 2.5182 → **2.5687** and `measured_bytes`
  59,119 → 45,842 — the doubled-file read reports 35,693 tokens, so 17,846.5 for the file (the S26 archive moved it
  31% off the old measurement); `max_tokens` 23,483 unchanged (a pin). The tracked-or-ignored ruling open since S23 is
  settled as **tracked**, matching the fork and the reason `.gitignore` already gives (the growth-run trigger reads the
  series, which survives a clone only if committed); its first row is committed here.

### 2026-10-01 · [ad hoc] Ledger trim: `CHANGELOG.md` → `docs/archive/CHANGELOG-through-2026-09-30.md` (96 record(s), 229,112 B → 17,036 B)

**Written by:** `methodology_trim.py` v1.5.0 — a tool action, not a session's judgment.
Moved the oldest **96** record(s) (2026-06-25 → 2026-09-26) out of [`CHANGELOG.md`](CHANGELOG.md) into
[`docs/archive/CHANGELOG-through-2026-09-30.md`](docs/archive/CHANGELOG-through-2026-09-30.md). Losslessness is asserted by L1 (records-zone concatenation), L2 (zone
pinning) and L3 (record partition), and is **re-derivable** — run [`docs/archive/CHANGELOG-through-2026-09-30.md.verify.sh`](docs/archive/CHANGELOG-through-2026-09-30.md.verify.sh)
rather than trusting a digest printed here. Live file 229,112 B → 17,036 B (−92.6%).

### 2026-10-01 · [ad hoc] Backfilled: PR #77 merged 2026-09-03 — the ledger trimmer shipped (`56997af`, merge `907a696`)

- **Action (backfill, not S28's):** [PR #77](https://github.com/KJ5HST/methodology/pull/77) (rmsharp, *Ship the ledger
  trimmer, with tests that run outside this fork* — read-set budgets, 2 of 4) merged at `907a696` on
  2026-09-03T01:38Z: one commit, `56997af` — `starter-kit/methodology_trim.py` and `tools/test_methodology_trim.py`,
  the `bin/_manifest.py` row, the trimmer's seed sections in `starter-kit/CHANGELOG.md` and `starter-kit/HANDOFFS.md`,
  dashboard twins and tests (9 files, +4,691/−6). Neither commit touched this root ledger, so the reconcile gap
  lost sight of it once a later commit edited the ledger (failure mode #27). Found by rmsharp's PR #83 review;
  verified in S27 (`docs/planning/parallel-sessions-plan.md` §8A, row 5). The release that carried it is v3.8.

### 2026-10-01 · [ad hoc] Housekeeping: the items S26 and S27 left open (in progress)

- **Action:** session S28 claimed on `main`. Operator: "Do not leave anything unfinished." This session covers the
  small open items: the PR #77 backfill, the due `CHANGELOG.md` trim, the `CLAUDE.md` density re-measure, the
  `.context-budget-history.jsonl` ruling, merged-branch cleanup, the PR #83 notice, and the oversight dashboard
  refresh. The larger items follow as their own sessions.

### 2026-10-01 · [ad hoc] S27 close-out — the decision receipt completed

- **Action:** S27's `HANDOFFS.md` receipt goes `status: pending` → `complete`; this entry closes the S27 claim entry
  (*Parallel-sessions plan: the twelve §8 decisions (in progress)*). Gate run at `5bab033`: `quality_ratchet: 11/11
  pass · 0 fail · 0 unmeasured · results 30d2a763be2b · manifest 58b9c63d75da`. Not done here, recorded as next
  steps: the PR #77 backfill and the due `CHANGELOG.md` trim found while deciding.

### 2026-10-01 · [ad hoc] Parallel-sessions plan ratified with amendments — §8A records the twelve decisions

- **Action:** S27, under the operator's delegation. `docs/planning/parallel-sessions-plan.md` gains §8A (decision
  table, phase amendments, §9A commands) and its Status moves from DRAFT to ratified-with-amendments. Main
  amendment, measured: `HANDOFFS.md` leaves `merge=union` (rmsharp's objection reproduced — two receipts fuse
  under the default and `zdiff3` styles, merge exit 0; whole only under `diff3`); `CHANGELOG.md` keeps it (trim
  against prepend merges clean at `--cut 1`/`--cut 3`, and the trimmer accepts the result). Also: D5 and FM #29
  wording per rmsharp (FM #29 named *Shared-state interference*); D6 gains a merged-PR ledger check (PR #77's
  `56997af` has no entry here — verified); D8 kept as a requirement and adapted to #87's clone; D11 deferred past
  Phase 5; D12 superseded — the plan ships as v4.1. Nothing implemented.

### 2026-10-01 · [ad hoc] Parallel-sessions plan: the twelve §8 decisions (in progress)

- **Action:** session S27 claimed on `main`. The operator delegated the plan's open decisions ("you do it", answering
  S26's next step (a)). Deliverable: the twelve §8 answers recorded in `docs/planning/parallel-sessions-plan.md`, each
  against rmsharp's PR #83 review and against what has changed since 2026-09-16 (v3.8 and v4.0 shipped; #87 rewrote
  `--source=github`); the claims that can be computed are measured, not assumed. Nothing in the plan is implemented.

### 2026-10-01 · [ad hoc] S26 close-out — the v4.0 receipt completed

- **Action:** S26's `HANDOFFS.md` receipt goes `status: pending` → `complete`. This entry closes the S26 claim entry
  below (*v4.0 — the open pull requests merged and released*), whose `CHANGELOG: pending` line it supersedes; that
  entry is not edited again (see the correction entry below). Gate run cited in the receipt: the one at the tag.

### 2026-10-01 · [ad hoc] v4.0 tagged and released

- **Action (non-commit):** annotated tag `v4.0` at `2f911c9` (tag object `64e5811`), pushed with `main`
  (`746c17a..2f911c9`); [GitHub Release v4.0](https://github.com/KJ5HST/methodology/releases/tag/v4.0) published
  2026-10-01T20:55:11Z, read back as Latest. Gate run at the tagged commit: `quality_ratchet: 11/11 pass · 0 fail ·
  0 unmeasured · results 30d2a763be2b · manifest 58b9c63d75da`. The release: [`CLAUDE.md` §Versioning](CLAUDE.md#versioning)
  v4.0 (pointer, not re-narrated).

### 2026-10-01 · [ad hoc] Correction: the S26 claim entry was edited by two later commits

- **What was wrong:** after PR #84's merge (`99377b3`) made *a committed entry is never edited* a rule of this ledger
  (`FRAMEWORK_APPARATUS.md` §The Action Ledger, *Lifecycle*), S26 kept the older one-entry-per-session habit and
  appended bullets to its own claim entry in `746c17a` (the merges and the tightening) and `d1c1154` (the §Versioning
  archive). Those bullets are accurate and stay; editing them back out would be a third edit. From `2f911c9` on, each
  commit and non-commit action has its own entry.

### 2026-10-01 · [ad hoc] Recorded: v3.8 tagged and released by rmsharp on 2026-09-30

- **Action (non-commit, not S26's):** rmsharp tagged `v3.8` at `6b29d3d` and published its GitHub Release
  (2026-09-30T23:01:13Z) with the README and §Versioning entries deferred; no ledger held it (failure mode #27 —
  reconcile-on-read cannot see a non-commit action). Found at S25's Orient; the deferred docs landed in `2f911c9`.

### 2026-10-01 · [ad hoc] v4.0 release documentation — `CLAUDE.md` §Versioning and `README.md` What's New for v3.8 and v4.0

- **Action:** S26. `CLAUDE.md` *Current version* v3.7 → v4.0; §Versioning gains the v3.8 entry (rmsharp tagged and
  released v3.8 on 2026-09-30 with its docs deferred) and the v4.0 entry; `README.md` What's New gains both, and its
  repository tree a `docs/versioning-archive.md` row. `CLAUDE.md` 40,771 → 45,842 B under its unchanged 59,168 B
  ceiling; `bin/check-links` OK; a sweep for `Current version`, `v3.7`/`v3.8`/`v4.0` and the old gate and test counts
  outside the ledgers found no other stale claim. The release itself: [`CLAUDE.md` §Versioning](CLAUDE.md#versioning)
  v4.0 (pointer, not re-narrated). This opens the ledger's first month heading, per *Placement*; the September entries
  below are not retrofitted.

### 2026-10-01 · [ad hoc] v4.0 — the open pull requests merged and released

- **Action:** session S26 on `main`. Operator: "Merge them and release 4.0." Merge #89 → #88 → #87 → #86 → #85 →
  #84 → #83 onto `main` locally, newest ledger entries first (the order S25's corrected receipt records), each
  `CHANGELOG.md` conflict resolved keep-both with `main`'s side on top; full suite and gate run on the merged tree;
  push; then the v4.0 release docs (README What's New, `CLAUDE.md` §Versioning — which also owes the undocumented
  v3.8), tag and GitHub Release. `CHANGELOG: pending` — results appended at close-out.
- **Seven merges** (claim `1befe64`), first-parent: [#89](https://github.com/KJ5HST/methodology/pull/89) `19f8d4f` →
  [#88](https://github.com/KJ5HST/methodology/pull/88) `19566b6` → [#87](https://github.com/KJ5HST/methodology/pull/87)
  `af8a693` → [#86](https://github.com/KJ5HST/methodology/pull/86) `a4eeef3` →
  [#85](https://github.com/KJ5HST/methodology/pull/85) `a9946c6` → [#84](https://github.com/KJ5HST/methodology/pull/84)
  `99377b3` → [#83](https://github.com/KJ5HST/methodology/pull/83) `d7768cb`. Ledgers merged keep-both with
  `git merge-file --union --diff3` — diff3 keeps git from refining the shared fence lines out of two prepended
  `HANDOFFS.md` receipts, the fusion rmsharp's #83 review demonstrated; `bin/check-handoff --all` after every merge
  (receipts S26 → S25 → S24 → S23). Two non-ledger conflicts: `.quality-gates.json` at #86 (two `min` floors →
  the larger of each) and `starter-kit/BOOTSTRAP.md` at #84 (#87's head + #84's tail, the resolution #87's body
  documents). #84's own entries keep their branch order below, per its new *Placement* rule.
- **Gate run on the merged tree (`d7768cb`):** `quality_ratchet: 11/11 pass · 0 fail · 0 unmeasured · results
  219197070a3b · manifest 21dd9f1c1d67` — `bin/tests.sh` 215/0. **Tightening owed and taken:** `tests-sh-passed`
  188 → 215, `context-budget-unit-tests` 140 → 145, `trimmer-unit-tests` 123 → 124 — `746c17a`; pushed
  `6b29d3d..746c17a`, and GitHub read back all seven PRs as MERGED.
- **Room for the release entries (operator's choice of three):** `CLAUDE.md` stood at 59,119 B under its pinned
  59,168 B resident ceiling. The v1.0–v2.9 §Versioning entries (17 entries, 18,537 B) moved **verbatim** to new
  `docs/versioning-archive.md` (canonical-only, not distributed), with a one-line pointer in their place — the
  archive body compared byte-equal to the span at `746c17a`. `CLAUDE.md` → 40,771 B; the ceiling is unchanged.

### 2026-10-01 · [ad hoc] Fit-gate end-to-end test skips, never fails, when the data refuse the fit

- **Action:** session S25 on branch `fix/context-budget-fit-skip` (from `main` at `6b29d3d`). S24's
  next step (a0): `tools/test_context_budget.py` `TestFitGateEndToEnd.setUp` skips only on calibrate()'s
  "not enough" refusal, but calibrate() has further refusals that depend on the machine's transcripts, not
  on the floor under test — a non-positive slope or an undefined R² (refused at every floor), and no
  variation in the regressor ("cannot fit") — so on such a machine the two tests FAIL instead of skipping
  (S24 measured it: 4 transcripts, slope −3.57, `bin/tests.sh` 138/1, `--run` 8/10). One file, RED first.
  Claimed at `1a36282`; results below.
- **The fix (one file, `tools/test_context_budget.py`):** `setUp` now skips on both stops calibrate() names
  ("not enough", "cannot fit"), then probes the admitting floor 0.0 and skips when the refusal there does not
  cite the floor — the data decided it, not the gate under test. A refusal that *does* cite the floor at 0.0 is
  not skipped: no defined R² is below 0.0, so it would mean calibrate() applied the wrong floor. New unit test
  `test_only_the_floor_refusal_names_the_floor` pins that word as the discriminator (118 → 119 tests).
  **RED first** — the natural failure no longer reproduces here (a 5th transcript turned the slope positive),
  so it was reproduced with a fixture `HOME` whose synthetic transcripts give each shape, tool and test
  unmodified: negative slope and flat response FAILED the presence control, no regressor variation FAILED
  both tests; after the fix all three skip, naming the cause, while a positive and a low-R² fixture still run
  and pass. Three mutant `calibrate()`s (ignores its floor, prints nothing, always refuses) are still caught —
  failed, never skipped — on both admitting fixtures and on this machine's real transcripts.
- **Gate run at `229f08d`:** `quality_ratchet: 10/10 pass · 0 fail · 0 unmeasured · results a3b034f8cabf ·
  manifest 97a7aab85b9a` — `bin/tests.sh` 139/0 again on this machine. **Tightening owed and taken:**
  `context-budget-unit-tests` 118 → 119 (the new pin test), per the manifest's standing rule — `02677ea`;
  re-run at the tightened manifest: `quality_ratchet: 10/10 pass · 0 fail · 0 unmeasured · results f5d8c427f056 ·
  manifest b2e7f7752273`.
- **PR opened (non-commit action):** [PR #89](https://github.com/KJ5HST/methodology/pull/89) from
  `fix/context-budget-fit-skip` at `02677ea`, read back from the API (OPEN, +60/−4, 4 files). **Not merged.**
- **Observed, not acted on:** every open PR (#83–#88) and this branch share base `6b29d3d`; `git merge-tree`
  shows each pair conflicting on the `CHANGELOG.md` top anchor except #84 (clean against all but #87, on
  `starter-kit/BOOTSTRAP.md`), plus #86×#87 on `.quality-gates.json` and this branch×#83 on `HANDOFFS.md`.
  The v3.8 tag and GitHub Release (rmsharp, 2026-09-30, at `6b29d3d`) are not yet in this ledger — the
  release-docs session records them. The operator's "clean everything up so we can merge and version" is
  sequenced in the S25 receipt's next steps, not started here.
- **Correction — merge order:** the receipt's first draft put #84 first; the operator proposed 88 → 87 → 84
  and a scratch-clone simulation of both orders backed it — same final tree except `CHANGELOG.md` order, where
  only newest-entries-first keeps a keep-both resolution newest-on-top (84-first put #88's 09-26 entry below
  #87's 09-21 ones); `bin/tests.sh` on the 88 → 87 → 84 tree 212/0. Receipt `next_steps` (b) corrected in place.

---

**Release history before v3.0 (v1.0 – v2.9):** not re-narrated here — see [`CLAUDE.md` §Versioning](CLAUDE.md#versioning)
for the per-version narrative and `README.md` §What's New for the public restatement. This ledger is
prepend-only from v3.0 forward (decision D5: an authoritative ledger needs no hole at its recent edge,
and duplicating §Versioning would violate cite-don't-restate).
