# 09 · Event-driven saga: choreography vs orchestration

## The idea

Placing an order spans three services: reserve stock, charge payment, schedule shipping.
There's no transaction across services, so if shipping fails, the earlier steps can't be
rolled back; they have to be **undone** by compensating actions (release stock, refund
payment). A sequence of local steps with compensations is a **saga**. There are two ways to
coordinate one:

- **Choreography:** no coordinator. Each service reacts to events and publishes its own.
- **Orchestration:** an orchestrator holds the flow, sends commands, and runs compensations
  in reverse order when a step fails.

## The problem it solves

Without a saga, a failure late in a multi-service flow leaves things half-done: stock held
for an order that will never ship, or a customer charged for nothing. And because messages
can be delayed or duplicated, the fix has to work even when the same message arrives twice,
or arrives late.

## How the code shows it

| File | What it shows |
| --- | --- |
| `services.py` | Inventory, payments and shipping, each with an action and an idempotent compensation; a queue-based bus that can deliver every message twice |
| `choreography.py` | Event reactions spread across services; fat events; `trace()` rebuilds an order's story from history |
| `orchestration.py` | `STEPS` in one list; per-order `SagaState`; compensations in reverse; `where_is()` |
| `tests/test_saga.py` | The same scenarios × both styles × with/without duplicate delivery: all reach the same end state |

**Read in this order:** `services.py` → `choreography.py` (the diagram at the top) →
`orchestration.py` → `tests/test_saga.py`.

**Things to notice:**

- Every scenario runs **4 ways** (2 styles × duplicate delivery on/off) through one parametrised fixture.
- Compare `test_choreography_needs_the_event_history_to_explain_an_order` with
  `test_orchestration_can_just_be_asked`. That difference is the main practical trade-off.
- `StockReserved` carries the customer, amount and postcode only because *later* services
  need them. In choreography, the event schema becomes the coupling.
- `InventoryService` keeps a **tombstone** for released orders, so a late duplicate request
  can't quietly reserve stock again after compensation.

## Trade-offs

| | Choreography | Orchestration |
| --- | --- | --- |
| Coupling | Services coupled only through event schemas | Services know nothing of each other; the orchestrator knows everyone |
| Seeing the flow | Spread across every subscriber | In one place (`STEPS`) |
| "Where is order 42?" | Rebuild it from event history | Look it up |
| Changing the flow | Touch several services | Usually one file |
| Risk | Hidden cycles, flows nobody fully understands | A central component that becomes a "god service" |

Choreography suits short flows with few steps, where services are owned by different teams.
Orchestration suits longer flows with real compensation logic, where someone must be able to
answer "what happened to this order?". In production, the orchestrator's state would be
persisted, often with a workflow engine such as Temporal. Commands and events would go
through a broker, published reliably with an outbox (topic 06).

## Further reading

- [Pattern: Saga](https://microservices.io/patterns/data/saga.html) by Chris Richardson.
- *Designing Data-Intensive Applications* (Kleppmann), chapter 9, on why distributed
  transactions are avoided in the first place.
