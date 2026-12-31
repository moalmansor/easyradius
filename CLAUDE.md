# Working Rules for This Repository

## What this project is
EasyRADIUS: a one-click installer and a simple, bilingual (English/Arabic) web
manager for FreeRADIUS, built so that anyone without networking knowledge can
run secure Wi-Fi, guest hotspots, plans, speed limits and data allowances.
The complete contract is `docs/specification.md`. Read it in full before doing
any work.

## Required reading at the start of every session
1. `docs/specification.md` — the contract. It wins over any assumption.
2. `docs/architecture.md` — the approved architecture and ERD (from Phase 0).
3. `docs/requirements-checklist.md` — every requirement and its status.
4. `docs/progress.md` — what is finished and where to resume.
5. `docs/decisions/` — decisions already made.
Then check the current branches, open pull requests and the latest CI results
before writing anything.

## Phases
Work is delivered in phases (Phase 0 to Phase 7, including the Phase 3.5
pilot, and Phase 5 split into 5a and 5b), defined in section 8.5 of the
specification. Rules:
- Execute one phase at a time, in order.
- Never start a phase whose predecessor's pull request has not been merged.
- Never leave placeholders, stubs, TODOs, mock data, or fake endpoints for
  anything inside the current phase's scope.
- Never drop, simplify or postpone a requirement without telling the owner,
  recording it in `docs/decisions/` and the checklist, and opening an issue
  labelled `later`.

## Ease of use
Every screen follows section 0 of the specification: plain words from the
glossary, a "What is this?" help on every setting, clear empty states,
confirmations before destructive actions, errors that say how to fix the
problem, English and Arabic (RTL), and a layout that works on phones.

## Branches and commits
- `main` is stable and is never committed to directly.
- One branch per phase: `phase-0-architecture`, `phase-1-foundation`,
  `phase-2-core`, `phase-3-sessions`, `phase-3.5-pilot`,
  `phase-4-secure-wifi`, `phase-5a-guests`, `phase-5b-devices`,
  `phase-6-operations`, `phase-7-hardening`.
- Conventional Commits: `feat:`, `fix:`, `docs:`, `test:`, `chore:`.
- Never force-push, rewrite history, or delete existing work.
- Never commit passwords, keys, certificates or real user data.

## Ending a run
Before the session ends (including when usage limits are reached), always:
1. Commit and push everything.
2. Update `docs/progress.md` with what was completed and the exact resume point.
A run that stops mid-phase is fine. A run that stops with uncommitted work is not.

## Pull requests
- One pull request per phase, from the phase branch into `main`, linked to the
  phase's issues and milestone.
- The description carries the full verification report from section 8.3:
  requirements checklist, test results (including RADIUS end-to-end and browser
  tests in English and Arabic), security check, regression check, ease-of-use
  check, screenshots, and the manual verification guide.
- All CI checks must pass.
- Never merge a pull request. After opening it, stop and wait for the owner.
