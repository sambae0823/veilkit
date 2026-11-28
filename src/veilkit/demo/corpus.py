"""Fixed-seed labeled demo corpus (owner: demo).

About 300 synthetic support tickets, Slack messages and emails for the
fictional company "Acme" and its fictional customers. Every record is
``{"id", "kind", "text", "entities": [{"start", "end", "type"}]}``.

No real personal data: names come from :mod:`veilkit.demo.names` and every
structured value comes from a reserved or test range (``.example`` emails and
URLs, ``555-01xx`` phones, area-``000`` SSNs, Luhn-valid ``400000`` test-BIN
cards, RFC 5737 IPs, and API keys that carry ``FAKE`` in their body).

Text is assembled from templates piece by piece, so every gold offset is
exact by construction: ``text[start:end]`` is the inserted value.

The corpus has a realistic consistency structure: a pool of recurring people
appears across records by full name, first name, ``@handle`` and email, so
L1 consistency and corpus learning are exercised. A minority of person
mentions (roughly 5-10%) use deliberately rare first names that no dictionary
contains and that never appear as a handle or email, so the benchmark shows
real failures.

About one record in ten mentions organizations standalone, with no email
domain, in varied everyday phrasing: legal-suffix forms ("Orvantis Inc."),
org-hint contexts ("Belqora wants the renewal", "vendor Tessivane"), and, in
about half of these records, bare names with no hint at all: after verbs and
prepositions, sentence-final and in lists ("we lost the deal to Tessivane",
"we switched from Marquell to Draxolin after Brivaro complained", "Renewals
for Korralis, Vantegra and Pemberlux"). The orgs are invented
(:data:`STANDALONE_ORGS`, :data:`BARE_ONLY_ORGS`) and never appear in an email
or URL. :data:`STANDALONE_ORGS` also appear with their legal suffix or a hint
elsewhere, as real orgs do; :data:`BARE_ONLY_ORGS` only ever appear in the
hint-less templates. Customer orgs also appear standalone ("Globex wants
...") as well as through their email domain.
"""

from __future__ import annotations

import random
import re
from collections.abc import Callable
from dataclasses import dataclass

from veilkit.demo.names import COMMON_FIRST_NAMES, LAST_NAMES, RARE_FIRST_NAMES

DEFAULT_SEED = 20251124

VENDOR = "Acme"
VENDOR_DOMAIN = "acme.example"
CUSTOMER_ORGS: tuple[str, ...] = (
    "Globex",
    "Initech",
    "Vandelay",
    "Brindlecorp",
    "Zantoro",
    "Kestrelline",
)

#: Invented organizations mentioned only standalone (never in an email or URL),
#: each with the legal suffix used in its suffixed form.
STANDALONE_ORGS: dict[str, str] = {
    "Orvantis": "Inc.",
    "Belqora": "GmbH",
    "Tessivane": "Ltd",
    "Marquell": "LLC",
    "Draxolin": "Corp.",
    "Pemberlux": "S.A.",
}

#: Invented organizations that only ever appear as a bare name (no legal
#: suffix, no email or URL), mostly in positions with no org cue.
BARE_ONLY_ORGS: tuple[str, ...] = (
    "Brivaro",
    "Korralis",
    "Vantegra",
    "Ostrelle",
    "Quandrix",
    "Tavimor",
)

#: Every 10th record (offset 4) is a standalone-org record: 30 of 300.
_ORG_RECORD_EVERY = 10
_ORG_RECORD_OFFSET = 4
#: Share of standalone-org mentions that are a customer org (which is also
#: seen through its email domain elsewhere) instead of an invented org.
_P_CUSTOMER_SORG = 0.3
#: Share of standalone-org records drawn from :data:`CUELESS_ORG_TEMPLATES`.
_P_CUELESS = 0.5

KINDS: tuple[str, ...] = ("ticket", "slack", "email")
_KIND_WEIGHTS = (0.4, 0.35, 0.25)

#: Probability that a rare-eligible person slot (one used only by name in its
#: template) is filled by a rare-name person. Tuned so rare names are roughly
#: 5-10% of all person mentions.
_P_RARE = 0.25

_N_AGENTS = 6
_N_CUSTOMERS = 30

Piece = tuple[str, "str | None"]  # (text, entity type or None for plain text)


@dataclass(frozen=True)
class Person:
    first: str
    last: str
    org: str
    domain: str
    rare: bool = False

    @property
    def full(self) -> str:
        return f"{self.first} {self.last}"

    @property
    def handle(self) -> str:
        return f"@{self.first.lower()}.{self.last.lower()}"

    @property
    def email(self) -> str:
        return f"{self.first.lower()}.{self.last.lower()}@{self.domain}"


# --------------------------------------------------------------------------
# Templates. Slots: {role.attr} for people (roles g, g2 = Acme agents; a, b =
# customers of the same org; attrs full, first, handle, email) and plain
# {slot} for values. A trailing digit (money2, ip2) asks for a second,
# independent value of the same kind.
# --------------------------------------------------------------------------

TEMPLATES: dict[str, tuple[str, ...]] = {
    "ticket": (
        "Subject: Cannot sign in since {date}\n\n"
        "Hi, this is {a.full} from {org}. Since {date} every sign-in attempt from {ip} "
        "fails with error 403. You can reach me at {phone} or {a.email} if you need "
        "more details.\n\nAssigned to {g.first} ({g.email})",
        "Subject: Duplicate charge on order #{oid}\n\n"
        "Customer {a.full} ({org}) reports being charged {money} twice on {date}. "
        "Card on file: {card}\nRefund approved by {g.full}; follow up with {a.first} "
        "by phone at {phone} once it posts.",
        "Subject: Leaked credential in support upload\n\n"
        "{a.first} from {org} pasted a production key into ticket TKT-{tk}:\n{key}\n"
        "Please rotate it today. The upload came from {ip} on {date}.\n\n– {g.first}",
        "Subject: Payroll export shows wrong SSN\n\n"
        "{a.full} at {org} says the payroll export lists SSN {ssn} for {b.full}, but "
        "that number belongs to someone else. The export ran on {date}. Escalated to "
        "{g.full}.",
        "Subject: Webhook failures from {org}\n\n"
        "Our endpoint {url} has returned 502 since {date}. Requests originate from "
        "{ip} and the account number is {oid}\n"
        "Contact: {a.full}, {a.email}, {phone}",
        "Subject: Invoice question\n\n"
        "Hello, {a.first} here from {org}. The invoice for {money} dated {date} does "
        "not match the quote of {money2} that {g.first} sent. Please call {phone} "
        "when you can.",
        "Subject: Account takeover suspected\n\n"
        "{a.full} ({a.email}) saw a login from {ip} on {date} that was not them. The "
        "recovery phone is {phone}. I locked the account and asked {g.first} to review "
        "the audit log at {url} for anything else.",
        "Subject: Transfer workspace ownership\n\n"
        "Please move the {org} workspace from {a.full} to {b.full}, effective {date}. "
        "{b.first} becomes the billing contact and the new card is {card}\n"
        "Thanks from the {VENDOR} support desk.",
        "Subject: Data deletion request\n\n"
        "{a.full} asked us to delete every record tied to {a.email} and the phone "
        "number {phone}. Their tax form listed SSN {ssn} which must also be purged "
        "by {date}. Owner: {g.full}",
    ),
    "slack": (
        "{g.handle}: can you check why {a.full} from {org} keeps getting 2FA texts at "
        "{phone}? they opened TKT-{tk} on {date}",
        "heads up {g2.handle}, someone committed {key} to the shared repo, revoking now",
        "{a.first} says the staging box at {ip} is down again, can someone ping "
        "{g.handle} or {g2.handle} about it",
        "ok synced with {a.full} ({a.handle}) and {org} wants the renewal at {money}, "
        "signing on {date}",
        "reminder: {b.first} from {org} needs the export link {url} before {date}",
        "{a.handle} thanks! I emailed the invoice to {a.email} and copied {b.email} too",
        "who owns {org}? {a.full} wrote in about a {money} overcharge on card {card}",
        "fyi {g.first} reset the password for {a.email}, the login attempts came from "
        "{ip} and {ip2}",
        "{g.first}: {a.first} at {org} called from {phone} and wants a callback before {time}",
        "{g2.handle} can you pair with {g.first} on the {org} migration? {a.first} "
        "expects a cutover plan by {date}",
    ),
    "email": (
        "From: {a.full} <{a.email}>\nTo: {g.email}\nSubject: Renewal for {org}\n\n"
        "Hi {g.first},\n\nWe are ready to renew at {money} starting {date}. Please send "
        "the order form to {b.full} ({b.email}) as well.\n\nThanks,\n{a.first}",
        "From: {g.full} <{g.email}>\nTo: {a.email}\nSubject: Your ticket TKT-{tk}\n\n"
        "Hello {a.first},\n\nI reset the API credentials for {org}. The old key {key} "
        "no longer works. If you see traffic from {ip} after {date}, call me at "
        "{phone} right away.\n\nBest,\n{g.first}",
        "From: {a.full} <{a.email}>\nTo: {g.email}\nSubject: Updated billing details\n\n"
        "Hi {g.first},\n\nPlease charge future invoices to {card} instead. For the "
        "tax form, the contractor SSN on file for {b.full} should read {ssn} and not "
        "the old one.\n\nRegards,\n{a.full}",
        "From: {a.full} <{a.email}>\nTo: {g.email}\nSubject: Introduction\n\n"
        "Hi {g.first},\n\nCopying {b.full}, who takes over the {org} account from "
        "{date}. Reach {b.first} at {b.email} or {phone} and our status page is "
        "{url}\n\nCheers,\n{a.first}",
        "From: {g.full} <{g.email}>\nTo: {a.email}\nSubject: Refund processed\n\n"
        "Hi {a.first},\n\nWe refunded {money} for order #{oid} on {date}. It should "
        "show up within a few days. Let {g2.first} or me know if it does not.\n\n"
        "{g.first} at {VENDOR}",
    ),
}

#: Records that mention organizations standalone. ``{sorg}`` is a bare org
#: name and ``{sorgfull}`` the same org with its legal suffix; ``{sorg2}`` and
#: ``{sorg3}`` are other orgs. ``{org}`` is the record's customer org as above.
#: Written as everyday support, chat and email phrasing. These templates give a
#: hint that a name is an organization: a legal suffix, or a word such as
#: customer, vendor, pilot, deal, contract or renewal next to it.
CUED_ORG_TEMPLATES: dict[str, tuple[str, ...]] = {
    "ticket": (
        "Subject: Onboarding {sorgfull}\n\n"
        "{sorgfull} signed on {date}. Customer {sorg} wants SSO before launch and the "
        "contact is {a.full} ({a.email}).\n\nOwner: {g.full}",
        "Subject: Reseller question from {org}\n\n"
        "{a.first} at {org} asks whether {sorg} can resell our plan. {sorg}'s contract "
        "with us ends on {date}. Assigned to {g.first}",
    ),
    "slack": (
        "{sorgfull} signed the order form today, {g.handle} can you kick off onboarding?",
        "{sorg} wants the renewal at {money} but only if SSO ships by {date}",
        "heads up: {sorg} is evaluating a competitor, {g.first} has the call on {date}",
        "{org} wants a joint pilot with {sorg} starting {date}",
        "can someone loop in legal on the {sorg} deal? {a.full} from {org} is asking too",
        "vendor {sorg} renewed for another year at {money}",
    ),
    "email": (
        "From: {g.full} <{g.email}>\nTo: {a.email}\nSubject: Partnership\n\n"
        "Hi {a.first},\n\nWe met the team from {sorgfull} last week. They would like an "
        "intro to {org} before {date}.\n\nBest,\n{g.first}",
    ),
}

#: Templates where the org is just a bare name in running text, with nothing
#: next to it that says "organization": after a verb or preposition,
#: sentence-final, or in a list.
CUELESS_ORG_TEMPLATES: dict[str, tuple[str, ...]] = {
    "ticket": (
        "Subject: Attachments missing after import\n\n"
        "{a.first} says the import from {sorg} dropped half the attachments. They "
        "moved everything over on {date}. Assigned to {g.first}",
        "Subject: Renewals due\n\n"
        "Renewals for {sorg}, {sorg2} and {sorg3} are due before {date}. {g.full} owns "
        "the follow-ups.",
        "Subject: Churn risk\n\n"
        "{a.full} told {g.first} they are comparing us with {sorg}. The next call is "
        "on {date}.",
    ),
    "slack": (
        "we switched from {sorg} to {sorg2} after {sorg3} complained about the invoices",
        "lost the deal to {sorg} today, {g.first} is writing up why",
        "after {sorg} complained we rolled back the release, {g2.handle} fyi",
        "does anyone know someone at {sorg}? {a.first} wants an intro",
        "finance flagged {sorg} for a late payment again",
        "{g.first} is meeting {sorg} and {sorg2} on {date}",
    ),
    "email": (
        "From: {a.full} <{a.email}>\nTo: {g.email}\nSubject: Re: {sorg} migration\n\n"
        "Hi {g.first},\n\nWe moved the {sorg} data over on {date} and the totals "
        "match.\n\nThanks,\n{a.first}",
        "From: {a.full} <{a.email}>\nTo: {g.email}\nSubject: Quarter update\n\n"
        "Hi {g.first},\n\nQuick update: {sorg} signed, {sorg2} is still deciding and we "
        "lost {sorg3} to a cheaper tool. Full numbers by {date}.\n\nThanks,\n{a.first}",
        "From: {g.full} <{g.email}>\nTo: {a.email}\nSubject: Intro\n\n"
        "Hi {a.first},\n\nThanks for connecting me with {sorg}. I will send them a "
        "proposal on {date}.\n\nBest,\n{g.first}",
    ),
}

_SLOT_RE = re.compile(r"\{(\w+?)(\d*)(?:\.(\w+))?\}")
_PERSON_ROLES = ("g", "g2", "a", "b")
_NAME_ATTRS = frozenset({"full", "first"})

_MONTHS = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)
_AREA_CODES = ("206", "212", "303", "312", "415", "512", "617", "702")
_IP_NETS = ("192.0.2", "198.51.100", "203.0.113")
_ALNUM = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789"
_UPPER_DIGITS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"


# --------------------------------------------------------------------------
# Value generators (reserved / test ranges only)
# --------------------------------------------------------------------------


def _rand(rng: random.Random, alphabet: str, k: int) -> str:
    return "".join(rng.choice(alphabet) for _ in range(k))


def _phone(rng: random.Random) -> str:
    area = rng.choice(_AREA_CODES)
    line = f"01{rng.randint(0, 99):02d}"
    fmt = rng.randrange(4)
    if fmt == 0:
        return f"{area}-555-{line}"
    if fmt == 1:
        return f"+1 {area}-555-{line}"
    if fmt == 2:
        return f"{area}.555.{line}"
    return f"+1 {area} 555 {line}"


def _ssn(rng: random.Random) -> str:
    return f"000-{rng.randint(1, 99):02d}-{rng.randint(1, 9999):04d}"


def _luhn_check_digit(partial: str) -> str:
    total = 0
    for i, ch in enumerate(reversed(partial)):
        d = int(ch)
        if i % 2 == 0:  # these positions are doubled once the check digit is appended
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return str((10 - total % 10) % 10)


def _card(rng: random.Random) -> str:
    partial = "400000" + _rand(rng, "0123456789", 9)
    digits = partial + _luhn_check_digit(partial)
    sep = rng.choice((" ", "-", ""))
    return sep.join(digits[i : i + 4] for i in range(0, 16, 4))


def _ip(rng: random.Random) -> str:
    return f"{rng.choice(_IP_NETS)}.{rng.randint(1, 254)}"


def _url(rng: random.Random, org: str) -> str:
    host = rng.choice((f"{org.lower()}.example", f"status.{VENDOR_DOMAIN}", f"app.{VENDOR_DOMAIN}"))
    path = rng.choice(("hooks/inbound", "exports", "incidents", "audit", "billing/invoices"))
    return f"https://{host}/{path}/{rng.randint(100, 9999)}"


def _key(rng: random.Random) -> list[Piece]:
    kind = rng.randrange(8)
    if kind == 0:
        return [("sk-FAKE" + _rand(rng, _ALNUM, 28), "API_KEY")]
    if kind == 1:
        return [("sk_live_FAKE" + _rand(rng, _ALNUM, 24), "API_KEY")]
    if kind == 2:
        return [("ghp_FAKE" + _rand(rng, _ALNUM, 32), "API_KEY")]
    if kind == 3:
        return [("github_pat_FAKE" + _rand(rng, _ALNUM, 36), "API_KEY")]
    if kind == 4:
        return [("AKIAFAKE" + _rand(rng, _UPPER_DIGITS, 12), "API_KEY")]
    if kind == 5:
        return [("xoxb-FAKE" + _rand(rng, _ALNUM, 28), "API_KEY")]
    if kind == 6:
        return [("AIzaFAKE" + _rand(rng, _ALNUM, 31), "API_KEY")]
    label = rng.choice(("api_key=", "token: ", "secret="))
    return [(label, None), ("FAKE" + _rand(rng, _ALNUM, 28), "API_KEY")]


def _date(rng: random.Random) -> str:
    month = rng.randint(1, 12)
    day = rng.randint(1, 28)
    year = 2025
    fmt = rng.randrange(4)
    if fmt == 0:
        return f"{year}-{month:02d}-{day:02d}"
    if fmt == 1:
        return f"{month:02d}/{day:02d}/{year}"
    if fmt == 2:
        return f"{_MONTHS[month - 1][:3]} {day}, {year}"
    return f"{day} {_MONTHS[month - 1]} {year}"


def _money(rng: random.Random) -> str:
    fmt = rng.randrange(6)
    if fmt == 0:
        return f"${rng.randint(20, 9999):,}.{rng.randint(0, 99):02d}"
    if fmt == 1:
        return f"${rng.randint(2, 250)}k"
    if fmt == 2:
        return f"€{rng.randint(50, 5000):,}"
    if fmt == 3:
        return f"£{rng.randint(10, 900)}.{rng.randint(0, 99):02d}"
    if fmt == 4:
        return f"USD {rng.randint(100, 50000):,}"
    return f"${rng.randint(1, 9)}.{rng.randint(1, 9)}M"


def _number_id(rng: random.Random) -> str:
    return str(rng.randint(100000, 9999999))


# --------------------------------------------------------------------------
# People
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class _Cast:
    agents: tuple[Person, ...]
    customers: tuple[Person, ...]
    rare: tuple[Person, ...]


def _build_cast(rng: random.Random) -> _Cast:
    firsts = list(COMMON_FIRST_NAMES)
    rng.shuffle(firsts)
    lasts = list(LAST_NAMES)
    rng.shuffle(lasts)
    # Rare people get surnames nobody else uses, so no handle or email ever
    # teaches a detector their name.
    rare_lasts, common_lasts = lasts[: len(RARE_FIRST_NAMES)], lasts[len(RARE_FIRST_NAMES) :]

    agents = tuple(
        Person(firsts[i], common_lasts[i % len(common_lasts)], VENDOR, VENDOR_DOMAIN)
        for i in range(_N_AGENTS)
    )
    customers = tuple(
        Person(
            firsts[_N_AGENTS + i],
            common_lasts[(_N_AGENTS + i) % len(common_lasts)],
            CUSTOMER_ORGS[i % len(CUSTOMER_ORGS)],
            f"{CUSTOMER_ORGS[i % len(CUSTOMER_ORGS)].lower()}.example",
        )
        for i in range(_N_CUSTOMERS)
    )
    rare = tuple(
        Person(
            first,
            rare_lasts[i],
            CUSTOMER_ORGS[i % len(CUSTOMER_ORGS)],
            f"{CUSTOMER_ORGS[i % len(CUSTOMER_ORGS)].lower()}.example",
            rare=True,
        )
        for i, first in enumerate(RARE_FIRST_NAMES)
    )
    return _Cast(agents, customers, rare)


# --------------------------------------------------------------------------
# Rendering
# --------------------------------------------------------------------------


def _person_attrs(template: str) -> dict[str, set[str]]:
    """Map each person role in ``template`` to the attributes it uses."""
    used: dict[str, set[str]] = {}
    for m in _SLOT_RE.finditer(template):
        name, digits, attr = m.groups()
        role = name + digits
        if attr is not None and role in _PERSON_ROLES:
            used.setdefault(role, set()).add(attr)
    return used


def _cast_record(rng: random.Random, cast: _Cast, template: str) -> tuple[dict[str, Person], str]:
    """Pick the record's people and organization.

    A rare-name person standing in for a customer is taken to work at that
    customer's organization, so ``{org}`` stays the original customer's org.
    """
    used = _person_attrs(template)
    g, g2 = rng.sample(cast.agents, 2)
    a = rng.choice(cast.customers)
    colleagues = [p for p in cast.customers if p.org == a.org and p != a]
    b = rng.choice(colleagues)
    people = {"g": g, "g2": g2, "a": a, "b": b}
    for role in ("a", "b"):
        attrs = used.get(role)
        if attrs and attrs <= _NAME_ATTRS and rng.random() < _P_RARE:
            other = people["b" if role == "a" else "a"]
            people[role] = rng.choice([p for p in cast.rare if p != other])
    return people, a.org


def _render(
    template: str,
    rng: random.Random,
    people: dict[str, Person],
    org: str,
    sorgs: list[tuple[str, str]] | None = None,
) -> tuple[str, list]:
    cache: dict[str, list[Piece]] = {}
    generators: dict[str, Callable[[], list[Piece]]] = {
        "date": lambda: [(_date(rng), "DATE")],
        "time": lambda: [("3pm", "DATE")],  # times are DATE; draws no randomness
        "money": lambda: [(_money(rng), "MONEY")],
        "phone": lambda: [(_phone(rng), "PHONE")],
        "ssn": lambda: [(_ssn(rng), "SSN")],
        "card": lambda: [(_card(rng), "CREDIT_CARD")],
        "ip": lambda: [(_ip(rng), "IP_ADDRESS")],
        "url": lambda: [(_url(rng, org), "URL")],
        "key": lambda: _key(rng),
        "oid": lambda: [(_number_id(rng), "NUMBER_ID")],
        "tk": lambda: [(str(rng.randint(1000, 9999)), None)],
        "org": lambda: [(org, "ORG")],
        "VENDOR": lambda: [(VENDOR, "ORG")],
    }
    for i, (sorg_name, sorg_suffix) in enumerate(sorgs or [], start=1):
        n = "" if i == 1 else str(i)
        generators[f"sorg{n}"] = lambda name=sorg_name: [(name, "ORG")]
        generators[f"sorgfull{n}"] = lambda name=sorg_name, sfx=sorg_suffix: [
            (f"{name} {sfx}", "ORG")
        ]
    person_types = {"full": "PERSON", "first": "PERSON", "handle": "HANDLE", "email": "EMAIL"}

    parts: list[str] = []
    entities: list[dict] = []
    pos = 0

    def emit(text: str, etype: str | None) -> None:
        nonlocal pos
        if etype is not None:
            entities.append({"start": pos, "end": pos + len(text), "type": etype})
        parts.append(text)
        pos += len(text)

    last = 0
    for m in _SLOT_RE.finditer(template):
        emit(template[last : m.start()], None)
        name, digits, attr = m.groups()
        key = name + digits
        if attr is not None:
            person = people[key]
            emit(getattr(person, attr), person_types[attr])
        else:
            if key not in cache:
                cache[key] = generators[key if key in generators else name]()
            for text, etype in cache[key]:
                emit(text, etype)
        last = m.end()
    emit(template[last:], None)
    return "".join(parts), entities


_CUSTOMER_SUFFIXES = ("Inc.", "Ltd", "LLC", "Corp.")


def _standalone_org_record(rng: random.Random, cast: _Cast) -> tuple[str, str, list]:
    """Render one standalone-org record with its own random stream.

    Each org slot is a customer org with probability :data:`_P_CUSTOMER_SORG`,
    else an invented one. :data:`BARE_ONLY_ORGS` are only drawn for
    :data:`CUELESS_ORG_TEMPLATES`, so they never appear next to an org hint.
    ``{sorg}``, ``{sorg2}`` and ``{sorg3}`` are distinct orgs.
    """
    kind = rng.choices(KINDS, weights=_KIND_WEIGHTS)[0]
    cueless = rng.random() < _P_CUELESS
    templates = CUELESS_ORG_TEMPLATES if cueless else CUED_ORG_TEMPLATES
    template = rng.choice(templates[kind])
    people, org = _cast_record(rng, cast, template)
    n_orgs = 1 + sum(f"{{sorg{i}}}" in template for i in (2, 3))
    sorgs: list[tuple[str, str]] = []
    taken = {org}
    for _ in range(n_orgs):
        if rng.random() < _P_CUSTOMER_SORG:
            name = rng.choice([o for o in CUSTOMER_ORGS if o not in taken])
            suffix = rng.choice(_CUSTOMER_SUFFIXES)
        else:
            pool = sorted(STANDALONE_ORGS)
            if cueless:
                pool += BARE_ONLY_ORGS
            name = rng.choice([o for o in pool if o not in taken])
            suffix = STANDALONE_ORGS.get(name, "")
        taken.add(name)
        sorgs.append((name, suffix))
    text, entities = _render(template, rng, people, org, sorgs)
    return kind, text, entities


def generate_corpus(seed: int = DEFAULT_SEED, n: int = 300) -> list[dict]:
    """Return ``n`` labeled records, identical for the same ``seed``.

    Every tenth record is a standalone-org record drawn from a separate random
    stream, so the other records are the same as without them.
    """
    rng = random.Random(seed)
    org_rng = random.Random(seed * 31 + 7)
    cast = _build_cast(rng)
    records: list[dict] = []
    for i in range(n):
        kind = rng.choices(KINDS, weights=_KIND_WEIGHTS)[0]
        template = rng.choice(TEMPLATES[kind])
        people, org = _cast_record(rng, cast, template)
        text, entities = _render(template, rng, people, org)
        if i % _ORG_RECORD_EVERY == _ORG_RECORD_OFFSET:
            kind, text, entities = _standalone_org_record(org_rng, cast)
        records.append(
            {"id": f"demo-{i + 1:04d}", "kind": kind, "text": text, "entities": entities}
        )
    return records
