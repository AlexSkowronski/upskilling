import pytest
from lending.value_objects import Isbn, Money


def test_isbn_is_normalised_so_equal_values_compare_equal():
    assert Isbn("978-0-13-468599-1") == Isbn("9780134685991")
    assert str(Isbn("9780134685991")) == "978-0-13-468599-1"
    assert len({Isbn("978-0-13-468599-1"), Isbn("9780134685991")}) == 1  # hashable


@pytest.mark.parametrize("bad", ["123", "978013468599X", "9780134685992"])
def test_invalid_isbns_cannot_exist(bad):
    with pytest.raises(ValueError):
        Isbn(bad)


def test_value_objects_are_immutable():
    with pytest.raises(AttributeError):
        Money(100).pence = 5  # type: ignore[misc]


def test_money_arithmetic_and_formatting():
    assert Money.gbp("1.50") + Money.gbp("0.75") == Money(225)
    assert str(Money(225)) == "£2.25"
    assert Money(25) * 4 == Money.gbp("1")
    assert min(Money(800), Money(900)) == Money(800)


@pytest.mark.parametrize("make", [lambda: Money(-1), lambda: Money(1) - Money(2),
                                  lambda: Money.gbp("0.001")])
def test_money_rejects_invalid_values(make):
    with pytest.raises(ValueError):
        make()
