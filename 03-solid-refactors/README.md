# 03 · SOLID refactors

## The idea

Each SOLID principle as a realistic **before → after** refactor. The "before" code works,
and is the kind you'll find in real codebases. The "after" code behaves identically (proven
by tests that compare the two) but is shaped so that the *expected* kinds of change are cheap.

## The problem it solves

Principles are easy to recite and hard to spot in real code. Each "before" file shows the
symptom you'd actually notice: a method four teams keep editing, an `if/elif` chain that
grows every sprint, an `isinstance` check that creeps in, a test fake with seven
`NotImplementedError` methods, a job you can't run without production credentials.

## How the code shows it

| Principle | Scenario | The symptom in `before.py` | The fix in `after.py` |
| --- | --- | --- | --- |
| **S**ingle Responsibility | Invoicing from a timesheet | One method parses, prices, lays out and emails | One unit per reason to change; a thin coordinator |
| **O**pen/Closed | Shopping-cart promotions | `if/elif` on promotion type, edited for every new promo | A class per promotion plus a registry; the engine never changes |
| **L**iskov Substitution | Bank accounts | `FixedTermDeposit.withdraw` always raises; fee batch fails half-way | Capabilities modelled honestly; contract tests for every subtype |
| **I**nterface Segregation | Document storage | 8-method interface for a widget that only reads | Small `Protocol`s per role; the store still satisfies all of them |
| **D**ependency Inversion | Nightly sales report | Job builds its own DB, S3 and Slack clients, reads env vars | Job owns small interfaces; a pure report; a composition root |

**For each principle,** read `before.py`, then `after.py`, then `tests/test_<principle>.py`.
Each test file has a test proving before and after behave the same, then tests showing
what the refactor made easy.

**Things to notice:**

- **SRP:** `test_refactor_keeps_the_exact_same_output` is a characterisation test. It's how
  you refactor safely: pin down today's behaviour first.
- **OCP:** the new promotion in `test_a_new_promotion_needs_no_edits_to_existing_code` is
  defined *inside the test*, without editing `after.py`.
- **LSP:** the contract tests run the same promises against every subclass. A subclass
  that can't pass them isn't a real subtype.
- **ISP:** compare `StubStoreForWidget` (8 methods) with `TinyReader` (2 methods) in `test_isp.py`.
- **DIP:** compare the six monkeypatches in `test_before_needs_six_patches_just_to_run` with
  the three tiny fakes below it.

## Trade-offs

Each "after" has more names and more pieces. Apply a principle when you feel the pain it
prevents, or can clearly see it coming. Typical signs: the second time you edit the
`if/elif`, the first time a test needs three patches, the first `isinstance` check on a
subclass. Applied too early, SOLID gives you speculative abstractions with one
implementation each.

## Further reading

- [Refactoring.Guru: code smells](https://refactoring.guru/refactoring/smells): the
  symptoms that point to each principle.
- *Clean Architecture* (Robert C. Martin), Part III: the principles in the author's own
  words, including the "one actor" definition of SRP used here.
