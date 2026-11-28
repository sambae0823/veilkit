"""Standalone organization detector, no ML (owner: core).

Finds organization names that appear without an email domain:

* **Legal suffixes:** one or more capitalized tokens followed by a company
  suffix (``Orvantis Inc.``, ``Belqora GmbH``, ``Smith & Co.``,
  ``Tessivane Pty Ltd``). The span covers the name and the suffix.
* **Contextual cues:** a capitalized word that is not a common word, a place,
  a product term or a first name, in an organization slot: after ``at``,
  ``from``, ``with``, ``customer``, ``client``, ``vendor``, ``partner`` or
  ``prospect`` ("Dana from Zantoro"), before a deal verb ("Zantoro wants the
  renewal", "Zantoro is evaluating ...") or before a possessive account noun
  ("Zantoro's contract").

The rules are conservative so ordinary capitalized prose is not flagged: a
cue word followed by two capitalized words ("with Dana Okafor") reads as a
person and is skipped, and person names keep priority over ORG through the
overlap resolver. :func:`org_core` gives the name without its suffix, which
corpus learning applies everywhere (see :mod:`veilkit.detectors.learn`).
"""

from __future__ import annotations

import re

from veilkit.detectors._words import COMMON_WORDS, words
from veilkit.detectors.names import is_first_name
from veilkit.types import EntityType, Span

#: Legal suffixes, longest first so "Pty Ltd" wins over "Pty". Case-sensitive.
LEGAL_SUFFIXES: tuple[str, ...] = (
    r"GmbH\s&\sCo\.\sKG",
    r"Pty\.?\sLtd\.?",
    r"Pty\.?\sLimited",
    r"Incorporated",
    r"Corporation",
    r"Limited",
    r"S\.p\.A\.",
    r"S\.A\.S\.",
    r"S\.r\.l\.",
    r"L\.L\.C\.",
    r"S\.A\.",
    r"B\.V\.",
    r"N\.V\.",
    r"&\sCo\.",
    r"GmbH",
    r"SARL",
    r"Inc\.?",
    r"LLC",
    r"LLP",
    r"Ltd\.?",
    r"Corp\.?",
    r"Co\.",
    r"PLC",
    r"plc",
    r"SpA",
    r"Srl",
    r"SAS",
    r"AG",
    r"SA",
    r"BV",
    r"NV",
    r"KG",
    r"Oy",
)

#: Words that belong inside an organization name ("Globex Systems Inc").
#: They are never trimmed from the front of a suffixed name and may extend a
#: cue match ("from Zantoro Analytics"), but are never an org on their own.
ORG_BODY_WORDS: frozenset[str] = frozenset(
    words(
        """
        group holdings labs lab systems solutions technologies technology tech industries
        international global partners capital ventures networks network software analytics
        consulting logistics media health healthcare energy foods financial bank insurance
        motors pharma pharmaceuticals digital data cloud security services enterprises
        studios studio works brands retail trading robotics dynamics interactive bio
        biotech medical manufacturing engineering construction airlines airways telecom
        communications electronics devices instruments materials chemicals
        """
    )
)

#: Common English words that often start a sentence or a title, beyond the
#: shared :data:`COMMON_WORDS` list. Lower-case keys.
COMMON_CAPITALIZED: frozenset[str] = frozenset(
    words(
        """
        everyone everybody anyone anybody someone somebody nobody noone none nothing
        something anything everything people folks guys all most many several few
        management leadership procurement accounting purchasing executive executives
        board staff finance legal ops hr it mom dad boss family friends somebody
        apparently honestly actually basically really maybe perhaps hopefully thankfully
        unfortunately fortunately meanwhile however therefore otherwise also besides
        noon midnight christmas easter thanksgiving halloween ramadan diwali hanukkah
        new year eve holiday holidays lunch dinner breakfast home work school church
        hospital airport station downtown headquarters hq campus site office
        please kindly note fyi heads up update reminder ping btw asap eod eow tbd
        north south east west northern southern eastern western central
        english spanish french german italian chinese japanese korean dutch swedish
        european american british asian african canadian australian indian
        success standup standups retro retrospective sprint sprints kickoff roadmap
        planning workshop conference offsite townhall allhands webinar training interview
        interviews review reviews launch budget budgets forecast strategy options estimates
        backlog sync scrum kanban agile okr okrs kpi kpis slides deck presentation dashboard
        portal console wiki handbook policy policies guidelines process workflow pipeline
        recruiting hiring payroll benefits facilities reception cafeteria parking lobby
        warehouse store shop factory headcount offer offers approval approvals signoff
        """
    )
)

#: Common places, so "from Berlin" or "at Heathrow" is not an organization.
PLACES: frozenset[str] = frozenset(
    words(
        """
        berlin munich hamburg frankfurt cologne madrid barcelona lisbon porto rome milan
        naples turin amsterdam rotterdam brussels antwerp zurich geneva basel stockholm
        oslo copenhagen helsinki dublin edinburgh glasgow manchester birmingham leeds
        liverpool bristol cardiff belfast warsaw prague budapest bucharest athens istanbul
        moscow kyiv tokyo osaka kyoto seoul beijing shanghai shenzhen hongkong singapore
        bangkok jakarta manila hanoi mumbai delhi bangalore bengaluru chennai hyderabad
        pune karachi lahore dubai doha riyadh cairo lagos nairobi johannesburg capetown
        toronto montreal vancouver ottawa calgary chicago boston seattle atlanta miami
        phoenix philadelphia detroit portland sacramento oakland brooklyn manhattan
        queens newark baltimore pittsburgh minneapolis nashville memphis charlotte
        raleigh tampa orlando vegas mexico bogota lima santiago buenos aires sao paulo rio
        melbourne brisbane perth auckland wellington europe asia africa america americas
        australia antarctica emea apac latam germany france spain portugal italy
        netherlands belgium switzerland austria sweden norway denmark finland ireland
        scotland england wales britain poland ukraine russia turkey greece japan korea
        vietnam thailand indonesia philippines malaysia pakistan bangladesh egypt nigeria
        brazil argentina chile peru colombia canada texas california ohio oregon
        nevada arizona utah colorado michigan illinois massachusetts pennsylvania jersey
        york heathrow gatwick stanford berkeley harvard oxford cambridge silicon valley
        """
    )
)

#: Product and technology terms that follow "with"/"from" but name no customer.
PRODUCT_TERMS: frozenset[str] = frozenset(
    words(
        """
        kubernetes terraform postgres postgresql mysql sqlite redis kafka excel outlook
        chrome firefox safari edge android ios macos okta gmail teams notion figma
        confluence zendesk hubspot webex sharepoint onedrive dropbox tableau snowflake
        datadog grafana jenkins ansible nginx mongo mongodb elasticsearch graphql
        typescript javascript golang bash ubuntu debian centos azure heroku vercel netlify
        cloudflare twilio sendgrid mailchimp shopify paypal visa mastercard amex bluetooth
        wifi word powerpoint sheets docs drive calendar meet gemini chatgpt copilot
        salesforce stripe intercom freshdesk asana trello monday airtable looker
        bigquery redshift databricks spark airflow lambda iam ec2 s3 kibana sentry
        pagerduty opsgenie splunk vault consul helm istio envoy prometheus
        """
    )
)

_NAME_TOKEN = r"[A-Z][\w'’&-]*"
_SUFFIX_ALT = "|".join(LEGAL_SUFFIXES)
#: A name token that is not itself the start of a legal suffix ("GmbH & Co. KG").
_NAME_WORD = rf"(?!(?:{_SUFFIX_ALT})(?![\w&])){_NAME_TOKEN}"
_SUFFIX_ORG_RE = re.compile(
    rf"(?<![\w&'’-])(?P<name>{_NAME_WORD}(?:(?: | & ){_NAME_WORD}){{0,4}}),? "
    rf"(?P<suffix>{_SUFFIX_ALT})(?![\w&])"
)
_SUFFIX_TAIL_RE = re.compile(rf",? (?:{_SUFFIX_ALT})$")

#: A candidate org word: Title case or CamelCase ("Zantoro", "BrindleCorp").
_CANDIDATE = r"[A-Z][a-z0-9]+(?:[A-Z][a-z0-9]+)*"

_PREFIX_CUE_RE = re.compile(
    r"(?<![\w-])(?:[Aa]t|[Ff]rom|[Ww]ith|[Cc]ustomer|[Cc]lient|[Vv]endor|[Pp]artner"
    rf"|[Pp]rospect) (?P<org>{_CANDIDATE})(?![\w'’-])"
)
_DEAL_VERBS = (
    r"wants|wanted|signed|renewed|churned|cancell?ed|upgraded|downgraded|agreed"
    r"|is (?:evaluating|considering|churning|renewing|piloting|trialing|trialling)"
    r"|has (?:churned|signed|renewed|cancell?ed|upgraded|downgraded)"
)
_ACCOUNT_NOUNS = (
    r"account|contract|renewal|team|invoice|invoices|subscription|workspace|plan|order"
    r"|deal|admin|admins|billing|legal|procurement|security|rollout|pilot|migration"
)
_POSTFIX_CUE_RE = re.compile(
    rf"(?<![\w'’-])(?P<org>{_CANDIDATE})(?:['’]s (?:{_ACCOUNT_NOUNS})| (?:{_DEAL_VERBS}))"
    r"(?![\w-])"
)
_NEXT_TITLE_RE = re.compile(r" ([A-Z][\w'’-]*)")
_PREV_WORD_RE = re.compile(r"([A-Za-z][\w'’-]*) $")

#: Lower-cased words that can never be an organization by themselves.
_STOP: frozenset[str] = COMMON_WORDS | COMMON_CAPITALIZED | PLACES | PRODUCT_TERMS


def _is_title(word: str) -> bool:
    return word[:1].isupper() and any(c.islower() for c in word[1:])


def is_org_candidate(word: str) -> bool:
    """True for a capitalized word that can stand alone as an org name.

    Rejects short words, common English words (months, weekdays, greetings,
    ticket vocabulary), places, product terms, org body words ("Systems") and
    dictionary first names.
    """
    low = word.lower()
    return (
        len(word) >= 3
        and _is_title(word)
        and low not in _STOP
        and low not in ORG_BODY_WORDS
        and not is_first_name(word)
    )


def org_core(name: str) -> str:
    """Return ``name`` without a legal suffix ("Orvantis Inc." -> "Orvantis")."""
    core = _SUFFIX_TAIL_RE.sub("", name.strip())
    return " ".join(core.split()) or name.strip()


def learnable_org(core: str) -> bool:
    """True when a detected org core is safe to apply corpus-wide.

    A single word must be an org candidate ("Zantoro"); multi-word names
    ("Globex Systems") are always distinctive enough.
    """
    tokens = core.split()
    if not tokens:
        return False
    if len(tokens) == 1:
        return is_org_candidate(tokens[0])
    return any(is_org_candidate(t) for t in tokens)


def _suffix_spans(text: str) -> list[Span]:
    spans = []
    for m in _SUFFIX_ORG_RE.finditer(text):
        tokens = list(re.finditer(rf"{_NAME_TOKEN}|&", m.group("name")))
        # Trim leading sentence words ("Thanks Globex Inc" -> "Globex Inc").
        while tokens and (
            tokens[0].group(0) == "&"
            or (
                tokens[0].group(0).lower() in _STOP
                and tokens[0].group(0).lower() not in ORG_BODY_WORDS
            )
        ):
            tokens.pop(0)
        if not tokens:
            continue
        start = m.start("name") + tokens[0].start()
        spans.append(Span(start, m.end(), EntityType.ORG, text[start : m.end()], source="orgs"))
    return spans


def _extend_body(text: str, end: int) -> int:
    """Extend a cue match over up to two following org body words."""
    for _ in range(2):
        m = _NEXT_TITLE_RE.match(text, end)
        if not m or m.group(1).lower() not in ORG_BODY_WORDS:
            break
        end = m.end(1)
    return end


def _looks_like_person(text: str, end: int) -> bool:
    """A following capitalized non-body word reads as "First Last"."""
    m = _NEXT_TITLE_RE.match(text, end)
    return bool(m) and m.group(1).lower() not in ORG_BODY_WORDS and _is_title(m.group(1))


def _cue_spans(text: str) -> list[Span]:
    spans = []
    for m in _PREFIX_CUE_RE.finditer(text):
        org = m.group("org")
        if not is_org_candidate(org):
            continue
        end = _extend_body(text, m.end("org"))
        if end == m.end("org") and _looks_like_person(text, end):
            continue
        spans.append(Span(m.start("org"), end, EntityType.ORG, text[m.start("org") : end], "orgs"))
    for m in _POSTFIX_CUE_RE.finditer(text):
        org = m.group("org")
        if not is_org_candidate(org):
            continue
        prev = _PREV_WORD_RE.search(text[max(0, m.start() - 64) : m.start()])
        if prev and _is_title(prev.group(1)) and prev.group(1).lower() not in _STOP:
            continue  # "Dana Okafor wants ..." is a person
        spans.append(Span(m.start("org"), m.end("org"), EntityType.ORG, org, source="orgs"))
    return spans


def detect_orgs(text: str) -> list[Span]:
    """Return standalone ORG spans (legal suffixes and contextual cues).

    Spans may overlap; :func:`veilkit.detectors.overlap.resolve_overlaps`
    picks the final set. ``source="orgs"``.
    """
    spans = _suffix_spans(text) + _cue_spans(text)
    spans.sort(key=lambda s: (s.start, s.end))
    return spans


__all__ = ["detect_orgs", "is_org_candidate", "learnable_org", "org_core"]
