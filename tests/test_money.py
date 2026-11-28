"""Money (v0.2 items 2 and 4): whole-span detection of US and European formats,
L1 consistent jittered fakes in the original format, L2 ranges, L3 placeholders."""

from __future__ import annotations

import random
import re
from decimal import Decimal

import pytest

from veilkit import Anonymizer, anonymize
from veilkit.detectors import detect
from veilkit.detectors.money import parse_money
from veilkit.replace.generalize import money_range
from veilkit.replace.mapping import Mapper
from veilkit.replace.money import JITTER, MIN_JITTER, jitter_factor
from veilkit.types import EntityType as T

FORMATS = [
    "€1.234,56", "1.234,56 EUR", "£619.08", "$10k", "USD 1,200", "$12,500.00", "$1.5M",
    "€300", "£40k", "EUR 50", "1,200 GBP", "$ 20", "€ 1 234,56", "1 234,56 €", "12,50 €",
    "100€", "USD1,200", "€1.234.567,89", "$1,234,567.89", "EUR 2.500", "3.5k EUR", "$0.99",
    "1 234,56 €", "$100 USD", "£7", "€2,5M",
]  # fmt: skip


def money_spans(text: str) -> list[str]:
    return [s.text for s in detect(text) if s.type is T.MONEY]


def digits_and_seps(value: str) -> str:
    return re.sub(r"[^\d.,]", "", value)


# --- detection ---------------------------------------------------------------


@pytest.mark.parametrize("money", FORMATS)
@pytest.mark.parametrize("template", ["paid {} yesterday", "total: {}.", "({}), thanks", "{}"])
def test_every_format_is_one_whole_span(money, template):
    assert money_spans(template.format(money)) == [money]


@pytest.mark.parametrize(
    ("money", "thousands", "decimal", "value"),
    [
        ("€1.234,56", ".", ",", "1234.56"),
        ("1.234,56 EUR", ".", ",", "1234.56"),
        ("€ 1 234,56", " ", ",", "1234.56"),
        ("$1,234.56", ",", ".", "1234.56"),
        ("€1.234", ".", "", "1234"),  # euro context: '.' groups thousands
        ("1.234 EUR", ".", "", "1234"),
        ("$1.234", "", ".", "1.234"),  # elsewhere a lone '.' is a decimal point
        ("€1,234", ",", "", "1234"),  # ',' + 3 digits groups thousands
        ("12,50 €", "", ",", "12.50"),  # ',' + 2 digits is a decimal comma
        ("$10k", "", "", "10000"),
        ("$1.5M", "", ".", "1500000"),
        ("€2,5M", "", ",", "2500000"),
    ],
)
def test_separators_disambiguated_by_context(money, thousands, decimal, value):
    amount = parse_money(money)
    assert amount is not None
    assert (amount.thousands, amount.decimal) == (thousands, decimal)
    assert amount.value == Decimal(value)


def test_bare_numbers_and_words_are_not_money():
    assert money_spans("version 1.234,56 of 2025 had 3 bugs") == []
    assert money_spans("the XUSD 100 token and 5 Mio") == []
    assert parse_money("1.234,56") is None


def test_same_value_in_different_notations_shares_a_key():
    keys = {parse_money(v).key for v in ["$1,200", "USD 1,200", "$1.2k", "1200 USD", "$1,200.00"]}
    assert keys == {"USD|1200"}


# --- no partial leak at any level ------------------------------------------------


@pytest.mark.parametrize("money", FORMATS)
@pytest.mark.parametrize("level", [1, 2, 3])
def test_no_part_of_an_amount_survives(money, level):
    out = anonymize(f"the renewal is {money} per year", level=level, salt="s")
    if level == 2:
        # The whole amount becomes its range; a round amount may equal a bound
        # ("$10k" -> "$10k–$100k"), which is the L2 generalization, not a split.
        assert out == f"the renewal is {money_range(money)} per year"
        return
    assert money not in out
    if level == 3:
        assert out == "the renewal is [MONEY_1] per year"
    # The number as written (without the currency) is gone too, e.g. "1.234,56".
    assert not re.search(rf"(?<![\d.,]){re.escape(money_number(money))}(?![\d])", out)


def money_number(money: str) -> str:
    return parse_money(money).number


def test_european_amount_at_l3_is_one_placeholder():
    assert anonymize("pay €1.234,56 today", level=3) == "pay [MONEY_1] today"
    assert anonymize("pay 1.234,56 EUR today", level=3) == "pay [MONEY_1] today"


def test_l2_ranges_parse_european_amounts():
    assert money_range("€1.234,56") == "€1k–€10k"
    assert money_range("1.234,56 EUR") == "1k–10k EUR"
    assert money_range("€ 1 234 567,89") == "€1M–€10M"
    assert money_range("EUR 2.500") == "EUR 1k–10k"
    assert anonymize("pay €1.234,56 today", level=2) == "pay €1k–€10k today"


# --- L1 fakes ----------------------------------------------------------------------


@pytest.mark.parametrize("money", FORMATS)
def test_l1_fake_keeps_currency_separators_spacing_precision_and_suffix(money):
    fake = Mapper("s").fake(T.MONEY, money)
    orig, new = parse_money(money), parse_money(fake)
    assert new is not None, fake
    assert fake != money
    assert (new.pre, new.sp1, new.sp2, new.mult, new.sp3, new.post) == (
        orig.pre, orig.sp1, orig.sp2, orig.mult, orig.sp3, orig.post,
    )  # fmt: skip
    assert new.decimals == orig.decimals
    assert new.decimal == orig.decimal
    # Grouping style is kept: a grouped fake uses the same thousands separator.
    used = {c for c in new.number if not c.isdigit()} - {orig.decimal}
    assert used <= {orig.thousands} - {""}


@pytest.mark.parametrize(
    ("money", "pattern"),
    [
        ("€1.234,56", r"€\d\.\d{3},\d{2}"),
        ("1.234,56 EUR", r"\d\.\d{3},\d{2} EUR"),
        ("£619.08", r"£\d{3}\.\d{2}"),
        ("$10k", r"\$\d{1,2}k"),
        ("USD 1,200", r"USD (?:\d,\d{3}|\d{3})"),
        ("€ 1 234,56", r"€ (?:\d \d{3}|\d{3}),\d{2}"),
        ("$1.5M", r"\$\d\.\dM"),
    ],
)
def test_l1_fake_shape(money, pattern):
    for salt in ("a", "b", "c", "d"):
        assert re.fullmatch(pattern, Mapper(salt).fake(T.MONEY, money))


def test_l1_consistent_within_a_run():
    anon = Anonymizer(level=1, salt="s")
    a = anon.anonymize("invoice for £619.08 sent")
    b = anon.anonymize("we refunded £619.08 today")
    fake = re.search(r"£[\d.]+", a).group(0)
    assert fake != "£619.08" and fake in b


def test_same_value_gets_the_same_jitter_across_notations():
    m = Mapper("s")
    a, b = m.fake(T.MONEY, "$1,200"), m.fake(T.MONEY, "USD 1,200")
    assert a[1:] == b[4:]


def test_l1_deterministic_per_salt():
    text = "renew at €1.234,56 or $10k, refund £619.08 and USD 1,200"
    assert anonymize(text, level=1, salt="x") == anonymize(text, level=1, salt="x")
    outs = {anonymize(text, level=1, salt=s) for s in ("x", "y", "z", "w")}
    assert len(outs) > 1


def test_jitter_factor_bounds_and_never_one():
    for i in range(2000):
        f = jitter_factor(b"salt%d" % (i % 7), f"USD|{i}")
        assert 1 - JITTER <= f <= 1 + JITTER
        assert abs(f - 1) >= MIN_JITTER


def test_jitter_is_about_fifteen_percent_for_large_amounts():
    rng = random.Random(1)
    for i in range(500):
        value = Decimal(rng.randint(10_000, 9_999_999)) / 100
        money = f"${value:,.2f}"
        fake = parse_money(Mapper(f"salt{i}").fake(T.MONEY, money))
        ratio = fake.value / value
        assert Decimal("0.849") <= ratio <= Decimal("1.151"), (money, fake)
        assert abs(ratio - 1) >= Decimal("0.019")


def test_never_equal_to_original_for_many_values_and_salts():
    rng = random.Random(7)
    values = [
        *(f"${n}" for n in range(0, 40)),  # tiny amounts: rounding collapses the jitter
        *(f"£{n}k" for n in range(1, 30)),
        *(f"€{rng.randint(0, 999)},{rng.randint(0, 99):02d}" for _ in range(100)),
        *(f"{rng.randint(1, 9)}.{rng.randint(0, 999):03d},{rng.randint(0, 99):02d} EUR"
          for _ in range(100)),
        *(f"USD {rng.randint(1, 99):,}" for _ in range(50)),
        "$0.01", "$0.00", "€0,05", "$1.5M", "$0.1M",
    ]  # fmt: skip
    for salt in ("a", "b", "c", "d", "e", "f"):
        m = Mapper(salt)
        for v in values:
            fake = m.fake(T.MONEY, v)
            assert fake != v
            assert parse_money(fake).value != parse_money(v).value, (salt, v, fake)


def test_fake_never_equals_or_contains_another_observed_amount():
    corpus = [f"paid ${n}" for n in range(1, 60)] + ["refund $12.50 and $3"]
    anon = Anonymizer(level=1, salt="s").fit(corpus)
    originals = {f"${n}" for n in range(1, 60)} | {"$12.50"}
    for text in corpus:
        out = anon.anonymize(text)
        for fake in re.findall(r"\$[\d.,]+", out):
            assert fake.rstrip(".") not in originals, (text, out)


def test_different_values_get_different_fakes():
    m = Mapper("s")
    values = [f"${n:,}" for n in range(100, 2000, 7)]
    fakes = [m.fake(T.MONEY, v) for v in values]
    assert len(set(fakes)) == len(values)


def test_l3_numbers_equal_amounts_consistently():
    out = anonymize("$1,200 now, $5 later, USD 1,200 again", level=3, salt="s")
    assert out == "[MONEY_1] now, [MONEY_2] later, [MONEY_1] again"


# --- more currencies and the Swiss apostrophe separator -------------------------

MORE_CURRENCIES = [
    "¥5000", "¥5,000", "￥12,000", "₹1,250", "₹1,25,000", "₩50,000", "₽1 200", "₺350,75",
    "R$ 1.234,56", "R$99", "C$45.00", "A$300", "NZ$ 80", "HK$ 1,200.50", "S$12", "US$5",
    "₪120", "₱500", "₴200",
    "JPY 5000", "5000 JPY", "JPY5000", "5000JPY", "CNY 88.80", "INR 1,25,000.50", "CHF 99",
    "CAD 45.99", "AUD 1,200", "SEK 1 200,50", "NOK 450", "DKK 1.234,50", "BRL 50,00",
    "KRW 1,000,000", "NZD 80", "HKD 120", "SGD 15.50", "MXN 350", "ZAR 1 000", "PLN 49,99",
    "CZK 1 250", "TRY 350,75", "RUB 5000", "120 CHF", "45.99 CAD", "2.5k SEK",
    "CHF 1’250.50", "CHF 1'250.50", "1’250.50 CHF", "CHF 12’345’678.90", "CHF 1'250",
]  # fmt: skip


@pytest.mark.parametrize("money", MORE_CURRENCIES)
@pytest.mark.parametrize("template", ["paid {} yesterday", "total: {}.", "({}), thanks", "{}"])
def test_more_currencies_are_one_whole_span(money, template):
    assert money_spans(template.format(money)) == [money]


@pytest.mark.parametrize(
    ("money", "currency", "value"),
    [
        ("¥5000", "JPY", "5000"),
        ("5000 JPY", "JPY", "5000"),
        ("¥1.234", "JPY", "1234"),  # no minor unit: '.' + 3 digits groups thousands
        ("₩1.000", "KRW", "1000"),
        ("R$ 1.234", "BRL", "1234"),  # Brazil groups with '.'
        ("R$ 1.234,56", "BRL", "1234.56"),
        ("₹1,25,000", "INR", "125000"),
        ("CHF 1’250.50", "CHF", "1250.50"),
        ("CHF 1'250.50", "CHF", "1250.50"),
        ("CHF 1.250", "CHF", "1.250"),  # elsewhere a lone '.' is a decimal point
        ("C$45", "CAD", "45"),
        ("₺350,75", "TRY", "350.75"),
    ],
)
def test_more_currencies_parse(money, currency, value):
    amount = parse_money(money)
    assert amount is not None
    assert amount.currency == currency
    assert amount.value == Decimal(value)


def test_symbol_and_code_share_a_key():
    assert parse_money("¥5000").key == parse_money("JPY 5,000").key == "JPY|5000"
    assert parse_money("R$ 50").key == parse_money("50 BRL").key
    assert parse_money("₹1,25,000").key == parse_money("INR 125000").key


@pytest.mark.parametrize(
    "text",
    [
        "don't panic, it's fine and we're done",  # ASCII apostrophes in words
        "the '90s were fine, rock'n'roll",
        "R2-D2 and R$ alone and $ alone",  # "R$" only with a number
        "JPY CHF and USD rates are up",  # codes only next to a number
        "the CAD 3D model and 5000JPYX",  # code glued to letters
        "PLEASE TRY 5 TIMES",  # all-caps English word, not the lira
        "PHP 8.2 and CHF-like CHFX 100",
        "XCHF 100 and chf 100",  # lower case and prefixed codes are not codes
        "version 1'250 and 1’250 items",  # a grouped number alone is not money
    ],
)
def test_no_false_positive_money(text):
    assert money_spans(text) == []


@pytest.mark.parametrize("money", MORE_CURRENCIES)
@pytest.mark.parametrize("level", [1, 3])
def test_more_currencies_leave_no_part_behind(money, level):
    out = anonymize(f"the renewal is {money} per year", level=level, salt="s")
    assert money not in out
    if level == 3:
        assert out == "the renewal is [MONEY_1] per year"
    assert not re.search(rf"(?<![\d.,'’]){re.escape(money_number(money))}(?!\d)", out)


@pytest.mark.parametrize("money", MORE_CURRENCIES)
def test_l1_more_currencies_keep_format(money):
    for salt in ("a", "b", "c"):
        fake = Mapper(salt).fake(T.MONEY, money)
        orig, new = parse_money(money), parse_money(fake)
        assert new is not None, fake
        assert new.value != orig.value
        assert (new.pre, new.sp1, new.sp2, new.mult, new.sp3, new.post) == (
            orig.pre, orig.sp1, orig.sp2, orig.mult, orig.sp3, orig.post,
        )  # fmt: skip
        assert (new.decimal, new.decimals) == (orig.decimal, orig.decimals)
        used = {c for c in new.number if not c.isdigit()} - {orig.decimal}
        assert used <= {orig.thousands} - {""}


@pytest.mark.parametrize(
    ("money", "pattern"),
    [
        ("¥5000", r"¥\d{4}"),  # zero-decimal currency keeps zero decimals
        ("JPY 5,000", r"JPY \d,\d{3}"),
        ("₩50,000", r"₩\d{2},\d{3}"),
        ("CHF 1’250.50", r"CHF \d’\d{3}\.\d{2}"),
        ("CHF 1'250.50", r"CHF \d'\d{3}\.\d{2}"),
        ("R$ 1.234,56", r"R\$ \d\.\d{3},\d{2}"),
        ("₹1,25,000", r"₹\d,\d{2},\d{3}"),  # lakh grouping kept
    ],
)
def test_l1_more_currencies_fake_shape(money, pattern):
    for salt in ("a", "b", "c", "d"):
        assert re.fullmatch(pattern, Mapper(salt).fake(T.MONEY, money))


@pytest.mark.parametrize("money", ["¥5000", "CHF 1’250.50"])
def test_follow_up_examples_at_l1_and_l3(money):
    text = f"the quote was {money} last week"
    l1 = anonymize(text, level=1, salt="s")
    assert money not in l1 and money_number(money) not in l1
    assert parse_money(re.search(r"the quote was (.+) last week", l1).group(1)) is not None
    assert anonymize(text, level=3, salt="s") == "the quote was [MONEY_1] last week"


def test_l2_ranges_for_more_currencies():
    assert money_range("¥5000") == "¥1k–¥10k"
    assert money_range("R$ 1.234,56") == "R$1k–R$10k"
    assert money_range("CHF 1’250.50") == "CHF 1k–10k"
    assert money_range("5000 JPY") == "1k–10k JPY"
