# 05 · Modular monolith

## The idea

One deployable application, split into modules with **hard boundaries**: each module owns
its data, exposes a small public API, and talks to other modules only through that API or
through events. You get most of the structure of microservices (clear ownership, independent
change) without the network, the distributed debugging, or the operations bill.

## The problem it solves

Most monoliths don't fail because they're one deployable. They fail because everything
can import everything. Billing reads the orders table directly, the catalog imports a helper
from checkout, a "temporary" shortcut becomes load-bearing, and soon no module can change
without breaking three others: the "big ball of mud".

The fix is to make the boundaries **real**, which means checked by a test, not just suggested
by folder names.

## How the code shows it

```
shop/
├── shared/api.py         EventBus (the shared kernel)
├── catalog/              api.py  + _store.py (private)
├── ordering/             api.py, events.py  + _orders.py (private)
├── billing/              api.py, events.py  + _invoices.py (private)
└── app.py                composition root: builds modules, wires events
boundaries/checker.py     reads every import and enforces the rules
```

**Allowed dependencies** (declared in `SHOP_RULES`, and checked to be acyclic):

```
billing ──▶ ordering ──▶ catalog
   └──────────┴────────────┴──▶ shared
```

**Read in this order:**

1. `tests/test_shop_flow.py`, the first test: an order flows through three modules.
2. `ordering/api.py`. It uses the catalog only through `CatalogApi`, and knows nothing about billing.
3. `billing/api.py`. It reacts to `OrderPlaced` from `ordering.events`.
4. `app.py`. `InvoicePaid → ordering.mark_paid` is wired here, which avoids an ordering ↔ billing cycle.
5. `boundaries/checker.py` and `tests/test_architecture.py`. The rules are enforced on every test run.

**Things to notice:**

- Modules hand out frozen DTOs (`ProductInfo`, `OrderSummary`), never their live records.
- The private modules start with `_`, and the checker turns that convention into a rule.
- While this topic was being built, the checker caught a real mistake: the event bus first
  lived in `shared/bus.py`, which isn't a public file. That's exactly what it's for.

## Trade-offs

Boundaries cost something: DTOs to copy data across, events where a direct call would be
quicker to write, and some duplication (billing keeps its own copy of the order total). A
modular monolith also still shares one process and one deployment, so a memory leak in one
module affects all of them, and modules can't scale independently. If that becomes a real
problem for one module, its clean boundary is exactly what makes it cheap to extract into a
separate service.

## Further reading

- "Modular Monoliths": Simon Brown's GOTO Berlin 2018 talk (search the title on YouTube).
- [import-linter](https://import-linter.readthedocs.io/): a ready-made tool for enforcing
  these rules in real Python projects.
