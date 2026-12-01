---
name: vibemin
description: Minimize AI-authored code and test changes while preserving behavior, style, and test strength. Use after implementing or refactoring code, when a diff is larger than necessary, when tests contain verbose classes/fixtures/mocks, or when asked to simplify, reduce LOC, reduce complexity, condense tests, or keep a patch minimal.
---

# Vibemin

Prefer the smallest maintainable patch that proves the requested behavior. Do not optimize
for compressed syntax or line count alone.

## Minimize production changes

1. Read the diff and repository instructions.
2. Before reduction, consolidate AI-authored tests deliberately into the minimum integration
   suite: one high-information golden path plus one case per independent security or failure
   boundary. Do this by review, not by letting a passing suite delete its own assertions.
3. Perform a security pass over authentication, authorization, tenant isolation, secrets,
   caching, input limits, logging, and dependencies. Add the resulting focused integration
   checks before minimization.
4. Identify the narrowest focused test plus the repository's non-mutating lint, format-check,
   strict typecheck, and security commands. Checks run in a disposable worktree where ignored
   files such as `.venv` and `node_modules` are absent, so reference tools by absolute path.
   When one check takes more than a few seconds, add `--time-budget SECONDS` so the run ends
   on time with the best verified candidate instead of being killed with nothing.
5. Leave tests, manifests/lockfiles, and visual files protected. Validate lock consistency and
   clean installation once with `--final-check`; do not spend every candidate on unchanged
   generated files.
6. Preview, review, then apply:

```sh
vibemin --subtract src/changed_area \
  --dry-run \
  --check "<focused test>" \
  --check "<lint/format/strict type check>" \
  --security-check "<focused security check>" \
  --final-check "<lock consistency or clean-install check>"

vibemin --subtract src/changed_area \
  --check "<focused test>" \
  --check "<lint/format/strict type check>" \
  --security-check "<focused security check>" \
  --final-check "<lock consistency or clean-install check>"
```

For a feature spanning several commits, use `--feature-base origin/main`. Vibemin reduces the
complete diff since the merge-base and leaves the result as working-tree changes to review
before amending or squashing the feature.

Never claim global minimality. Report the removed and retained diff units and the checks used.

## Re-derive before you subtract

`vibemin` deletes lines. It cannot turn a mechanism into the one line that should have been
written. When a feature diff is far larger than its requirement, re-derive it first:

1. From the requirement alone, list the places the change must touch, one line each, and the
   single line that goes at each. Use what the framework and libraries already provide. A new
   module, helper, dependency or generic mechanism needs a reason that list cannot meet.
2. Write an acceptance command that states the requirement as something observable, such as a
   header on a response or a property in an exported file. Do not derive it from the existing
   implementation or its tests. It must fail on the baseline.
3. Let a fresh agent, given only the requirement and step 1 as its instruction, write the
   feature from the baseline, and let `vibemin` decide. Put the acceptance and check commands
   in its prompt and tell it to run them before it finishes: a one-shot rewrite that breaks an
   existing test is rejected.

```sh
vibemin --feature-base origin/main \
  --accept "<acceptance command>" \
  --check "<existing suite>" --check "<lint/format/strict type check>"
```

When every command passes and the rewrite has fewer diff units, it is kept as
`refs/vibemin/rewrite` and the checkout stays as it was. Start a branch from that ref, read
the diff, then run the normal reduction there. Keep the acceptance command outside the
repository so the rewriting agent cannot edit it. `--check` commands must be valid at the
baseline plus the rewrite, so do not point them at the oversized feature's own test files.

## Clean up structure first

`vibemin` only deletes lines that are already in the diff. The structural cleanups a human
reviewer typically makes after an AI-written feature need a rewrite, so do them by hand over
every file the feature touched, before the reduction run:

- Collapse an abstract base class, interface or protocol that has exactly one implementation
  into the concrete class.
- Replace a helper that rebuilds the same client, connection or handle on every call with one
  attribute built once in the constructor.
- Delete optional pass-through parameters whose only job is to thread that same object from
  one method to the next (`client=None` followed by `if client is None: client = self.get()`).
- Make required configuration fail fast at startup (`os.environ[...]` or the project's
  require-env helper) instead of reading an optional value and failing later on `None`.
- Inline attributes that hold a configuration value used in one place.
- Remove docstrings, parameter blocks and comments that restate names. Keep a line only when it
  states a contract the code cannot show, such as what a `None` return means or what errors
  propagate.
- Drop the imports and test lines these removals orphan.
- Leave no scaffolding in the branch you push: planning notes, probe scripts, debug logging and
  commented-out code go.

Rerun the full relevant suite after these edits, then run `vibemin` on the result.

## Refactor an existing test suite

First propose structure; `vibemin` only removes lines already present in the diff.

- Prefer flat, isolated test functions when no shared object state is required.
- Build files and payloads in memory.
- Keep one high-information golden-path test covering interacting output rules.
- Keep one additional test per independent failure mode or boundary.
- Remove framework behavior tests, private-helper tests, mock choreography, and cases already
  implied by a stronger test.
- Preserve readability: do not create dense one-liners merely to reduce LOC.

Before editing, record the passing suite and its mutation result. Coverage is only a fallback;
executing a line does not prove an assertion checks it.

### Preserve the same test cases

When simplifying fixtures or bodies without merging cases, preserve deterministic collection
output:

```sh
vibemin --subtract tests/area \
  --reduce-tests \
  --check "pytest -q tests/area" \
  --preserve-output "pytest --collect-only -q tests/area | sed '/collected in/d'"
```

### Condense or merge test cases

Do not preserve collection output when test IDs are intentionally changing. Require the same
killed-mutant set or an agreed mutation threshold instead:

```sh
vibemin --subtract tests/area \
  --reduce-tests \
  --check "pytest -q tests/area" \
  --test-strength-check "<command that verifies the mutation baseline>"
```

Every retained test must catch a distinct plausible defect. Explain that defect in the review,
not necessarily as a comment in the code.

## Guardrails

- Never minimize test files with ordinary test success as the sole oracle.
- Never minimize manifests or lockfiles merely because an existing environment still runs.
- Never minimize CSS or visual assets without deterministic screenshot/DOM preservation.
- Never relax or omit strict TypeScript checks to obtain a smaller diff.
- Require a separate security oracle for auth, tenant, session, token, or secret changes.
- Never weaken assertions, remove boundary coverage, or lower mutation thresholds to pass.
- Never include mutating formatters in `--check`; use formatter check mode.
- Stop if the original candidate fails, checks are flaky, or required ignored files are absent
  from the disposable worktree.
- Review the resulting diff and rerun the full relevant suite in the real checkout.
