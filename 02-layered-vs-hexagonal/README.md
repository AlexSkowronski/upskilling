# 02 · Layered vs hexagonal architecture

## The idea

The same meeting-room booking service, built twice. **Layered**: API → service → data
access, each layer calling the one below. **Hexagonal (ports and adapters)**: the domain sits
in the middle and depends on nothing; the outside world plugs in through interfaces
(*ports*) that the application owns, implemented by swappable *adapters*.

## The problem it solves

In the layered version, business logic sits *on top of* infrastructure. The service creates
its own SQLite connection and SMTP emailer, reads the system clock directly, and part of the
booking rules (overlaps) lives in SQL. So:

- Testing a booking rule needs a database, a frozen clock and a patched emailer, which is
  **four monkeypatches** in `tests/test_layered.py`.
- The API maps errors to status codes by matching error *text*. Reword a message and a
  409 silently becomes a 400.
- Adding a CLI or queue consumer means copying or restructuring the service.

## How the code shows it

```
booking_layered/                  booking_hexagonal/
├── api.py          (top)         ├── domain/model.py        ← rules only, pure Python
├── service.py      (middle)      ├── application/
├── data_access.py  (bottom)      │   ├── ports.py           ← interfaces the app needs
└── notifications.py              │   └── use_cases.py       ← BookRoom, CancelBooking
                                  ├── adapters/
                                  │   ├── inbound/http.py, cli.py           (drive the app)
                                  │   └── outbound/sqlite_repository.py,    (driven by it)
                                  │        in_memory.py, email_notifier.py
                                  └── bootstrap.py           ← wires adapters to ports
```

**Read in this order:**

1. `booking_layered/service.py`, then `tests/test_layered.py`. Notice the patching.
2. `booking_hexagonal/domain/model.py`. All the rules, including the overlap rule that was
   in SQL, with no imports from outside the standard library.
3. `application/ports.py` and `use_cases.py`. The use case talks only to interfaces.
4. `tests/test_hex_use_cases.py`. The same behaviours, tested with zero patching.
5. `tests/test_hex_repository_contract.py`. One set of tests run against **both** the
   in-memory and SQLite repositories, which is what lets you trust the fake.
6. `adapters/inbound/cli.py`. A second entry point added without touching the core.
7. `bootstrap.py`, and the last test in `test_hex_adapters.py`. Switching the whole app to
   SQLite is one argument.

**Things to notice:**

- Every import arrow points inward: `adapters → application → domain`, never the reverse.
- Errors are types (`SlotUnavailable`, `NotAllowed`), so adapters map them with a table.
- The in-memory repository returns *copies*, so a use case that forgets `save()` fails in
  tests just as it would against a real database.
- `use_cases.py` notes a real-world gap, the check-then-insert race, and how production
  systems close it with a database constraint.

## Trade-offs

Hexagonal costs more files and more indirection: a reader has to jump from the use case to
the port to the adapter. For a CRUD app with few rules (an admin screen over a table), the
layered version is simpler and perfectly fine. Hexagonal pays off when the business rules
are the valuable part, when you need several entry points, or when infrastructure is
likely to change.

## Further reading

- [Hexagonal architecture](https://alistair.cockburn.us/hexagonal-architecture/): Alistair
  Cockburn's original article.
- *Architecture Patterns with Python* (Percival & Gregory), chapters 1–6. This topic follows
  the same approach.
