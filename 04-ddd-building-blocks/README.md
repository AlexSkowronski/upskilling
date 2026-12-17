# 04 · DDD building blocks

## The idea

Domain-Driven Design's *tactical* patterns, applied to a library lending system: value
objects, entities, aggregates, domain events, repositories, an application service, and an
anti-corruption layer between two bounded contexts. The goal is a model where business
rules live in one obvious place and can't be bypassed.

## The problem it solves

In a typical codebase, "can this member borrow?" is checked in an API handler, again in a
batch job, and slightly differently in an admin screen. A loan row gets updated directly by
some script, skipping the fine check. An ISBN is a `str` that might be malformed anywhere.
Two requests load the same record, and the second save silently wipes out the first.

DDD's answer: put the rules *inside* the objects that own the data, and make the only way to
change that data go through those rules.

## How the code shows it

| Building block | Where | What to notice |
| --- | --- | --- |
| Value objects | `value_objects.py` | `Isbn` validates its checksum; `Money` stores whole pence and can't go negative. Once built, always valid. |
| Entity | `Loan` in `model.py` | Equal by `loan_id`, not by its fields (`test_entities_are_equal_by_identity_not_by_values`) |
| Aggregate | `Member`, `HoldQueue` in `model.py` | All rules checked in the root's methods; `loans` is a read-only tuple |
| Domain events | `events.py` | Recorded by aggregates, published after saving |
| Domain policy | `policies.py` | Fines are a library-wide rule, configurable, used by `Member` |
| Repository | `repositories.py` | One per *aggregate* (no `LoanRepository`), with optimistic concurrency via `version` |
| Application service | `application.py` | Load one aggregate → call it → save → publish. No business rules. |
| Cross-aggregate flow | `on_copy_returned` in `application.py` | Returning a book (Member) moves the hold queue (HoldQueue) via an event, not in one transaction |
| Bounded contexts and ACL | `membership_acl.py` | The Membership team's `Patron` is translated into Lending's own `BorrowerProfile` |

**Suggested reading order:** `value_objects.py` → `model.py` (the `Member` class first) →
`tests/test_member_aggregate.py` → `application.py` → `tests/test_lending_service.py` →
`membership_acl.py`.

**Things to notice:**

- `Member.renew` takes `title_has_holds` as an argument instead of looking it up. An
  aggregate never loads another aggregate; the application service fetches the fact and
  passes it in.
- `test_return_triggers_the_next_hold_via_an_event` shows the full event chain:
  `CopyReturned` → hold queue updated → `HoldReady` → notification.
- `test_optimistic_concurrency_stops_lost_updates` shows the "two tabs open" bug being caught.

## Trade-offs

DDD's tactical patterns are heavy for simple CRUD. If most of your logic is "save the form",
they add ceremony without benefit. They pay off when the domain has real rules that change
often and must hold everywhere: lending limits, pricing, eligibility, compliance. Eventual
consistency between aggregates is also a real cost. A hold might become ready a moment
*after* the return is saved, and the UI has to cope with that.

## Further reading

- *Domain-Driven Design Distilled* (Vaughn Vernon): the short, practical introduction.
- [Effective Aggregate Design](https://www.dddcommunity.org/library/vernon_2011/) (Vaughn
  Vernon): why aggregates should be small and reference each other by id.
