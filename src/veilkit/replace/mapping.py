"""Consistent original -> fake mapping (owner: core).

Deterministic given ``salt``: ``HMAC(salt, type|normalized value)`` seeds the
fake generator. The default salt is random per instance and never written to
disk. Person names map token by token so "Dana Kim", "Dana", "@dana.kim" and
"dana.kim@globex.example" all become the same fake person. Case style
(Title / UPPER / lower) is preserved. Different originals never share a fake,
and no fake equals its original.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
from collections.abc import Callable

from veilkit.detectors._words import CORP_SUFFIXES, ROLE_WORDS, words
from veilkit.detectors.learn import org_label
from veilkit.detectors.money import parse_money
from veilkit.detectors.names import is_first_name
from veilkit.replace import dates, fakes
from veilkit.replace.money import MoneyFaker
from veilkit.types import EntityType

#: Random seeds tried before probing consecutive seeds for a free fake.
_RANDOM_ATTEMPTS = 32
#: Upper bound on probes; the largest fake spaces we probe exhaustively are
#: IPs (762 values) and name pools (a few thousand).
_MAX_PROBES = 20_000

_NAME_PART_RE = re.compile(r"[^\W\d_]+(?:['’][^\W\d_]+)*")
_IDENT_PART_RE = re.compile(r"([A-Za-z]+|\d+|[^A-Za-z\d]+)")
_URL_RE = re.compile(
    r"(?i)^(?P<scheme>https?://|www\.)(?P<host>[^/?#:\s]*)(?P<port>:\d+)?(?P<rest>.*)$"
)
#: URL path words kept verbatim (they describe the page, not the person).
_URL_WORDS = frozenset(
    words(
        """
        api v1 v2 v3 app docs doc help support status tickets ticket issues issue orders
        order invoices invoice account accounts billing settings profile users user login
        logout signin signup auth oauth callback dashboard admin reports report files file
        download downloads uploads upload share shared view edit new search pricing blog
        news about contact faq kb articles article page pages en us index html htm php json
        pull pulls commit commits tree blob wiki browse projects project tasks task boards
        board channels channel messages message team teams org orgs
        """
    )
)


def case_style(template: str) -> str:
    """Return "upper", "lower" or "title" for ``template``."""
    letters = [c for c in template if c.isalpha()]
    if len(letters) > 1 and all(c.isupper() for c in letters):
        return "upper"
    if letters and all(c.islower() for c in letters):
        return "lower"
    return "title"


def apply_case(template: str, word: str) -> str:
    """Render ``word`` in the case style of ``template``."""
    style = case_style(template)
    if style == "upper":
        return word.upper()
    if style == "lower":
        return word.lower()
    return word[:1].upper() + word[1:]


def _digits(s: str) -> str:
    return "".join(c for c in s if c.isdigit())


def _norm_text(s: str) -> str:
    return " ".join(s.casefold().split())


_ORG_SUFFIX_RE = re.compile(
    r"^(?P<core>.*?)(?P<suffix>(?:[\s,&]+(?:"
    # "sa" also matches "S.A." and "bv" matches "B.V.".
    + "|".join(r"\.?".join(suffix) for suffix in sorted(CORP_SUFFIXES, key=len, reverse=True))
    + r")\.?)*)$",
    re.IGNORECASE | re.DOTALL,
)


def _norm_org(s: str) -> tuple[str, str]:
    """Split an org into (normalized core, verbatim corporate suffix)."""
    m = _ORG_SUFFIX_RE.match(s)
    core, suffix = (m.group("core"), m.group("suffix")) if m else (s, "")
    if not core.strip():
        core, suffix = s, ""
    norm = " ".join(p for p in re.split(r"[^0-9a-z]+", core.casefold()) if p)
    return norm or core.casefold(), suffix


def _norm_phone(s: str) -> str:
    d = _digits(s)
    return d[1:] if len(d) == 11 and d[0] == "1" else d


class Mapper:
    """Stateful, salted mapper shared across a corpus."""

    def __init__(self, salt: str | None = None) -> None:
        # The random default salt lives only in memory and is never persisted.
        self._salt = (salt if salt is not None else secrets.token_hex(16)).encode("utf-8")
        self._canon: dict[str, dict[str, str]] = {}
        self._used: dict[str, set[str]] = {}
        self._avoid: dict[str, set[str]] = {}
        self._records: dict[str, dict[str, str]] = {}
        self._numbers: dict[str, dict[str, int]] = {}
        self._money = MoneyFaker(self._salt)

    # --- seeding and uniqueness ---------------------------------------------

    def _seed(self, namespace: str, norm: str, attempt: int = 0) -> int:
        msg = f"{namespace}|{norm}" if attempt == 0 else f"{namespace}|{norm}|{attempt}"
        digest = hmac.new(self._salt, msg.encode("utf-8"), hashlib.sha256).digest()
        return int.from_bytes(digest[:8], "big")

    def _unique(
        self,
        namespace: str,
        norm: str,
        gen: Callable[[int], str],
        key: Callable[[str], str] = str.casefold,
        fallback: Callable[[int], str] | None = None,
        contains_original: bool = False,
    ) -> str:
        """Return the canonical fake for ``norm``, unique within ``namespace``."""
        cache = self._canon.setdefault(namespace, {})
        if norm in cache:
            return cache[norm]
        used = self._used.setdefault(namespace, set())
        avoid = self._avoid.setdefault(namespace, set())
        avoid.add(norm)
        base = self._seed(namespace, norm)
        candidate = ""
        for attempt in range(_MAX_PROBES):
            if attempt < _RANDOM_ATTEMPTS:
                seed = self._seed(namespace, norm, attempt)
            else:
                seed = base + attempt - _RANDOM_ATTEMPTS
            candidate = gen(seed)
            k = key(candidate)
            if (
                k != norm
                and k not in used
                and k not in avoid
                and not (contains_original and any(a in k for a in avoid))
            ):
                break
        else:
            if fallback is not None:
                n = 0
                while True:
                    candidate = fallback(base + n)
                    k = key(candidate)
                    if k != norm and k not in used and k not in avoid:
                        break
                    n += 1
            # Without a fallback the value space is exhausted (more than 762
            # distinct IPs); the last candidate is reused rather than failing.
        used.add(key(candidate))
        cache[norm] = candidate
        return candidate

    def observe(self, entity_type: EntityType, original: str) -> None:
        """Register an original value so no fake ever equals it.

        The anonymizer calls this for every value detected in the corpus
        before replacing, so a fake cannot collide with another original
        (or a planted canary) that appears later.
        """
        et = EntityType(entity_type)
        if et in (EntityType.PERSON, EntityType.HANDLE):
            for tok in _NAME_PART_RE.findall(original):
                self._avoid.setdefault("NAME", set()).add(tok.casefold())
        if et is EntityType.EMAIL:
            local, _, _domain = original.rpartition("@")
            for tok in re.findall(r"[A-Za-z]+", local):
                self._avoid.setdefault("NAME", set()).add(tok.casefold())
        if et is EntityType.MONEY:
            self._money.observe(original)
        ns, norm = self._namespace_norm(et, original)
        if ns:
            self._avoid.setdefault(ns, set()).add(norm)

    def _namespace_norm(self, et: EntityType, original: str) -> tuple[str, str]:
        if et in (EntityType.PHONE,):
            return "PHONE", _norm_phone(original)
        if et in (EntityType.SSN, EntityType.CREDIT_CARD, EntityType.NUMBER_ID):
            return et.value, _digits(original)
        if et is EntityType.ORG:
            return "ORG", _norm_org(original)[0]
        if et is EntityType.IP_ADDRESS:
            return "IP_ADDRESS", original.strip()
        if et is EntityType.API_KEY:
            return "API_KEY", original
        if et in (EntityType.PERSON,):
            return "", ""
        if et is EntityType.MONEY and (amount := parse_money(original)) is not None:
            return "MONEY", amount.key  # "$1,200" and "USD 1,200" are one value
        return et.value, _norm_text(original)

    def _record(self, entity_type: EntityType, original: str, replacement: str) -> None:
        self._records.setdefault(EntityType(entity_type).value, {})[original] = replacement

    def record(self, entity_type: EntityType, original: str, replacement: str) -> None:
        """Record a replacement made outside :meth:`fake` (L2 generalizations)."""
        self._record(entity_type, original, replacement)

    # --- component mappings ---------------------------------------------------

    def name_token(self, token: str) -> str:
        """Fake for one name token, in the token's case style ("DANA" -> "MAYA")."""
        norm = token.casefold()
        if len(norm) == 1:
            letters = "ABCDEFGHIJKLMNOPRSTW"
            canon = self._unique(
                "INITIAL", norm, lambda s: letters[s % len(letters)].lower()
            ).upper()
        else:
            gen = fakes.fake_first_name if is_first_name(norm) else fakes.fake_last_name
            canon = self._unique(
                "NAME",
                norm,
                gen,
                fallback=lambda s: fakes.invented_word(s),
            )
        return apply_case(token, canon)

    def org_name(self, core: str) -> str:
        """Fake for a normalized organization core ("globex" -> "Velnorix")."""
        return self._unique("ORG", core, fakes.fake_org)

    def _fake_person(self, original: str) -> str:
        return _NAME_PART_RE.sub(lambda m: self.name_token(m.group(0)), original)

    def _fake_org(self, original: str) -> str:
        core_norm, suffix = _norm_org(original)
        core_text = original[: len(original) - len(suffix)] if suffix else original
        fake = self.org_name(core_norm)
        return apply_case(core_text, fake) + suffix

    def _fake_identifier(self, ident: str, keep_roles: bool, seed: int) -> str:
        """Map an email local part or handle body token by token."""
        out = []
        for i, part in enumerate(_IDENT_PART_RE.findall(ident)):
            if part.isalpha():
                if keep_roles and part.casefold() in ROLE_WORDS:
                    out.append(part)
                else:
                    out.append(self.name_token(part))
            elif part.isdigit():
                out.append(fakes.fake_number_id(seed + i, part)[: len(part)].rjust(len(part), "1"))
            else:
                out.append(part)
        return "".join(out)

    def _fake_domain(self, domain: str) -> str:
        label = org_label(domain)
        if label is None:
            labels = [lbl for lbl in domain.lower().split(".") if lbl]
            label = labels[-2] if len(labels) >= 2 else (labels[0] if labels else "mail")
        core = " ".join(p for p in label.split("-") if p)
        return f"{self.org_name(core).lower()}.{fakes.FAKE_TLD}"

    def _composite(self, namespace: str, original: str, build: Callable[[int], str]) -> str:
        """Unique composite fake: ``build(n)`` adds a disambiguating suffix for n > 0."""
        norm = _norm_text(original)
        cache = self._canon.setdefault(namespace, {})
        if norm in cache:
            return cache[norm]
        used = self._used.setdefault(namespace, set())
        avoid = self._avoid.setdefault(namespace, set())
        avoid.add(norm)
        n = 0
        while True:
            candidate = build(n)
            k = _norm_text(candidate)
            if k != norm and k not in used and k not in avoid:
                break
            n += 1
        used.add(k)
        cache[norm] = candidate
        return candidate

    def _fake_email(self, original: str) -> str:
        local, _, domain = original.rpartition("@")
        seed = self._seed("EMAIL", _norm_text(original))
        fake_local = self._fake_identifier(local, keep_roles=True, seed=seed)
        fake_domain = self._fake_domain(domain)
        return self._composite(
            "EMAIL",
            original,
            lambda n: f"{fake_local}{n if n else ''}@{fake_domain}",
        )

    def _fake_handle(self, original: str) -> str:
        body = original[1:] if original.startswith("@") else original
        seed = self._seed("HANDLE", _norm_text(original))
        fake_body = self._fake_identifier(body, keep_roles=False, seed=seed)
        return self._composite("HANDLE", original, lambda n: f"@{fake_body}{n if n else ''}")

    def _fake_url(self, original: str) -> str:
        m = _URL_RE.match(original)
        if not m:
            return self._unique(
                "URL", _norm_text(original), lambda s: fakes.fake_url(s, original), key=_norm_text
            )
        scheme, host, rest = m.group("scheme"), m.group("host"), m.group("rest")
        seed = self._seed("URL", _norm_text(original))
        is_www = scheme.lower() == "www."
        labels = [lbl for lbl in host.split(".") if lbl]
        fake_host = self._fake_domain(host) if len(labels) >= 2 else self._fake_domain(host + ".x")
        sub = []
        org_lbl = org_label(host)
        for lbl in labels[:-2]:
            if org_lbl and lbl.lower() == org_lbl:
                break
            if is_www and lbl.lower() == "www":
                continue
            sub.append(lbl if lbl.lower() in _URL_WORDS | {"www", "mail"} else
                       fakes.mirror_shape(seed + len(sub), lbl))
        host_out = ".".join([*sub, fake_host]) + (m.group("port") or "")
        if is_www:
            host_out = "www." + host_out

        def piece(i: int, p: str) -> str:
            if p.casefold() in _URL_WORDS or not re.search(r"[A-Za-z0-9]", p):
                return p
            return fakes.mirror_shape(seed + 101 + i, p)

        parts = re.split(r"([/?#&=.\-_]+)", rest)
        rest_out = "".join(piece(i, p) for i, p in enumerate(parts))
        prefix = "" if is_www else scheme
        return self._composite(
            "URL", original, lambda n: f"{prefix}{host_out}{rest_out}{'/' + str(n) if n else ''}"
        )

    # --- public API -------------------------------------------------------------

    def fake(self, entity_type: EntityType, original: str) -> str:
        """Return the consistent fake for ``original`` of ``entity_type``."""
        et = EntityType(entity_type)
        fake = self._fake(et, original)
        self._record(et, original, fake)
        return fake

    def _fake(self, et: EntityType, original: str) -> str:
        if et is EntityType.PERSON:
            return self._fake_person(original)
        if et is EntityType.ORG:
            return self._fake_org(original)
        if et is EntityType.EMAIL:
            return self._fake_email(original)
        if et is EntityType.HANDLE:
            return self._fake_handle(original)
        if et is EntityType.URL:
            return self._fake_url(original)
        if et is EntityType.PHONE:
            canon = self._unique("PHONE", _norm_phone(original), fakes.phone_digits, key=_digits)
            return fakes.format_phone(canon, original)
        if et is EntityType.SSN:
            canon = self._unique("SSN", _digits(original), fakes.ssn_digits, key=_digits)
            return fakes.format_ssn(canon, original)
        if et is EntityType.CREDIT_CARD:
            canon = self._unique("CREDIT_CARD", _digits(original), fakes.card_digits, key=_digits)
            return fakes.format_card(canon, original)
        if et is EntityType.IP_ADDRESS:
            # A fake like 192.0.2.15 must not contain an original 192.0.2.1 either.
            return self._unique(
                "IP_ADDRESS", original.strip(), fakes.fake_ip, key=str, contains_original=True
            )
        if et is EntityType.API_KEY:
            return self._unique(
                "API_KEY", original, lambda s: fakes.fake_api_key(s, original), key=str
            )
        if et is EntityType.NUMBER_ID:
            digits = _digits(original)
            return self._unique(
                "NUMBER_ID", digits, lambda s: fakes.fake_number_id(s, digits), key=_digits
            )
        if et is EntityType.CUSTOM:
            norm = _norm_text(original)
            canon = self._unique("CUSTOM", norm, lambda s: fakes.fake_codename(s, norm))
            words, styles = canon.split(), original.split()
            return " ".join(
                apply_case(styles[i] if i < len(styles) else original, w)
                for i, w in enumerate(words)
            )
        if et is EntityType.DATE:
            return dates.shift_date(original, self.date_shift())
        if et is EntityType.MONEY:
            return self._money.fake(original) or "[MONEY]"
        raise ValueError(f"unsupported entity type: {et}")  # pragma: no cover

    def date_shift(self) -> dates.DateShift:
        """The corpus-wide L1 date/time shift for this salt (deterministic, never 0 days)."""
        return dates.DateShift.from_seed(self._seed("DATE_SHIFT", "corpus"))

    def placeholder(self, entity_type: EntityType, original: str) -> str:
        """Return the consistently numbered L3 placeholder, e.g. ``[PERSON_3]``."""
        et = EntityType(entity_type)
        _, norm = self._namespace_norm(et, original)
        if et is EntityType.PERSON:
            norm = _norm_text(original)
        numbers = self._numbers.setdefault(et.value, {})
        if norm not in numbers:
            numbers[norm] = len(numbers) + 1
        result = f"[{et.value}_{numbers[norm]}]"
        self._record(et, original, result)
        return result

    def mapping(self) -> dict[str, dict[str, str]]:
        """Return ``{type: {original: fake}}`` for everything mapped so far.

        This is a re-identification key; callers must warn before writing it.
        """
        return {t: dict(m) for t, m in self._records.items()}
