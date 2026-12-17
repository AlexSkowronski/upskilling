# 08 · Testing strategy

## The idea

Four testing techniques that matter most once code is past the toy stage, each shown on the
same subscription-billing code:

1. **Fakes over mocks:** test outcomes, not calls, so refactors don't break the tests.
2. **Characterisation (golden master) tests:** pin down what legacy code does before changing it.
3. **Contract tests:** prove your fakes behave like the real thing.
4. **Property-based tests:** state rules that hold for *all* inputs, and let a tool hunt for counter-examples.

## The problem it solves

Teams often have plenty of tests and still don't trust them. Some tests break on every
refactor, because they check *how* code calls its dependencies, so people stop refactoring.
Legacy code goes untouched because nobody knows what it really does. Fakes quietly drift
from reality, so green tests hide real bugs. And example-based tests only check the inputs
someone thought of.

## How the code shows it

| Technique | Test file | What to notice |
| --- | --- | --- |
| Mocks vs fakes | `test_mocks_vs_fakes.py` | The same behaviour tested both ways, against V1 and a refactored V2. Mock tests **fail on V2** (marked `xfail(strict=True)`); fake tests pass on both, unchanged. |
| Golden master | `test_characterisation.py` + `golden/quotes.json` | 352 recorded results from `legacy_quote` (errors included); the refactored `quote` must match all of them. |
| Contract tests | `test_payment_contract.py` | One suite run against `FakePaymentGateway` **and** the real `HttpPaymentGateway` replaying recorded sandbox responses. |
| Property-based | `test_properties.py` | Hypothesis checks `split_evenly` never loses a penny, `add_month` handles 31 Jan → 28 Feb, and `quote ≡ legacy_quote` for random inputs. |

The code under test is in `subscriptions/`. `renewals.py` (V1 and V2), `pricing.py` (legacy
and refactored), `gateway.py` (the real adapter) and `fakes.py`.

**Read in this order:** `renewals.py` → `test_mocks_vs_fakes.py` → `pricing.py` →
`test_characterisation.py` → `test_payment_contract.py` → `test_properties.py`.

**Things to notice:**

- Run `uv run pytest 08-testing-strategy -rx` to see the two expected failures listed with
  their reasons.
- `test_the_odd_rule_is_preserved_and_visible`: the golden master preserves a strange rule
  (FIRSTYEAR does nothing on monthly plans) *and* makes it visible, so it can be raised with
  the product owner instead of being silently "fixed".
- `test_fake_rerunning_the_same_day_never_charges_twice` checks a real production risk
  (a re-run job) through outcomes alone.

## Trade-offs

- Fakes are code you maintain. Contract tests are what keep that cost worthwhile.
- Mocks still have a place: at the true edge of the system, when "this call happened" *is* the
  behaviour (an email was sent, a metric was emitted). Prefer recording fakes even there when
  they're cheap.
- Golden masters lock in bugs as well as features. They're scaffolding for a refactor, so
  replace them with intentional tests once the code is understood.
- Property tests need good properties. "Doesn't crash" is weak; "sums to the total" and
  "matches the old implementation" are strong.

## Further reading

- [Mocks Aren't Stubs](https://martinfowler.com/articles/mocksArentStubs.html) by Martin
  Fowler: the classic on state-based vs interaction-based testing.
- [Hypothesis documentation](https://hypothesis.readthedocs.io/): property-based testing for Python.
