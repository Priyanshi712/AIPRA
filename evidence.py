"""Conservative evidence checks for questions about an individual researcher."""

import re
import unicodedata


_NAME = r"[^\W\d_]+(?:[-'’][^\W\d_]+)*"
_CAPITALIZED = r"[A-Z][^\W\d_]+(?:[-'’][^\W\d_]+)*"
_PERSON = re.compile(
    rf"(?i:\b(?:dr\.?|prof\.?|professor))\s+"
    rf"(?P<name>{_NAME}\s+(?:[A-Z]\.\s+)?{_NAME}(?:\s+{_CAPITALIZED})?)"
)
_CONTRIBUTOR = re.compile(
    r"(?i:\b(?:contributions? (?:of|by)|research by|papers by|scientist|researcher|"
    r"(?:what did|how did|how has)(?=.*\b(?:contribut|discover|research|publish))))\s+"
    rf"(?P<name>{_CAPITALIZED}(?:\s+{_CAPITALIZED}){{1,2}})\b"
)
_POSSESSIVE = re.compile(
    rf"\b(?P<name>{_CAPITALIZED}\s+{_CAPITALIZED})['’]s\s+"
    r"(?i:(?:scientific )?(?:contributions?|research|papers|discoveries))\b"
)
_FILLER = set("""
    what who how did does has have had was were are the and for from with about
    his her their scientific contributions contribution contribute contributed
    made make research studies study papers work field published publications
    discover discovered discoveries findings key main major significant known
""".split())


def words(text: str) -> list[str]:
    text = unicodedata.normalize("NFKD", text.casefold())
    return re.findall(r"[^\W_]+", "".join(c for c in text if not unicodedata.combining(c)))


def researcher_subject(question: str) -> tuple[str, set[str]] | None:
    """Return the name and subject words for recognizable single-person questions."""
    match = _PERSON.search(question) or _POSSESSIVE.search(question) or _CONTRIBUTOR.search(question)
    if not match:
        return None
    name = re.sub(r"['’]s$", "", match["name"], flags=re.I)
    remainder = question[:match.start()] + " " + question[match.end():]
    topic = {w for w in words(remainder) if len(w) > 2 and w not in _FILLER}
    return name, topic


def matching_passage(source: dict, name: str, topic: set[str]) -> str:
    """Require the person's name and subject in source text, never a generated answer."""
    title = source.get("title") or ""
    snippet = source.get("snippet") or ""
    first, *middle, last = words(name)
    # Allow a middle initial in the publication even when omitted in the question.
    between = " ".join(middle) + " " if middle else r"(?:\w )?"
    full_name = re.compile(rf"\b{first} {between}{last}\b")
    in_title = full_name.search(" ".join(words(title)))
    if not in_title and not full_name.search(" ".join(words(snippet))):
        return ""

    for line in re.split(r"\n+|(?<!\b[A-Z]\.)(?<!Dr\.)(?<=[.!?])\s+(?=[A-Z])", snippet):
        line = line.strip(" #*-•\t")
        tokens = words(line)
        if len(tokens) < 6 or len(line) > 550 or "?" in line:
            continue
        if last not in tokens and not (in_title and tokens[0] in {"he", "she", "his", "her", "they", "their"}):
            continue
        if topic and len(topic.intersection(tokens)) < min(2, len(topic)):
            continue
        if re.search(r"\b(no (?:credible |reliable |verified )?(?:evidence|record|information)|unverified|fictional|cannot verify)\b", line, re.I):
            continue
        return line
    return ""
