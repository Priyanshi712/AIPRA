"""Rank search evidence and check attribution before displaying an answer."""

import re
import unicodedata
from urllib.parse import urlsplit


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
_STOP = _FILLER | set("""
    why when where which this that these those into can could would should will
    explain describe give tell between difference differences compare versus
    briefly short answer please using used also more most such its they their
    than like one some only both all through during other while because each
    there them then may very being often due much many types comparison use
    provide need needs want help please example examples information details
""".split())
_SOCIAL = {"facebook.com", "instagram.com", "tiktok.com", "quora.com",
           "reddit.com", "pinterest.com", "x.com", "twitter.com"}
_INSTITUTIONS = (".edu", ".gov", ".ac.uk", ".edu.au", ".ac.in", ".arxiv.org",
                 ".doi.org", ".nature.com", ".science.org", ".esa.int")
SUMMARY_WORDS = 65
_BOILERPLATE = re.compile(
    r"\b(?:study pack|flashcards?|quiz questions|free trial|sign up|subscribe|"
    r"book a demo|contact us|learn more|privacy policy|all rights reserved|"
    r"skip to content|accept cookies|table of contents|click here|buy now|"
    r"this (?:guide|article|blog|post)|we (?:will|'ll) (?:explore|discuss)|"
    r"you['’]ve got|in this tutorial|that['’]s the power)\b", re.I
)


def words(text: str) -> list[str]:
    text = unicodedata.normalize("NFKD", text.casefold())
    return re.findall(r"[^\W_]+", "".join(c for c in text if not unicodedata.combining(c)))


def terms(text: str) -> set[str]:
    """Light normalization for matching, retaining acronyms, names and numbers."""
    return {w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith(("ss", "is", "us", "ics")) else w
            for w in words(text) if w not in _STOP and (len(w) > 2 or w in {"ai", "ml", "uk", "us", "eu"})}


def rank_sources(sources: list, question: str, limit: int, *, researcher=False) -> list:
    """Prefer relevant, independent sources. A domain alone never qualifies a result."""
    topic = terms(question)
    ranked = []
    seen_content = set()
    for source in sources:
        try:
            host = (urlsplit(source["url"]).hostname or "").removeprefix("www.")
        except ValueError:
            continue
        if not host or any(host == d or host.endswith("." + d) for d in _SOCIAL):
            continue
        text = source["snippet"]
        overlap = topic & terms(source["title"] + " " + text)
        if not researcher and topic and len(overlap) < min(3, (len(topic) + 2) // 2):
            continue
        score = len(overlap) + int(("." + host).endswith(_INSTITUTIONS))
        ranked.append((score, host, source))

    preferred, additional = [], []
    seen_hosts = set()
    for _, host, source in sorted(ranked, key=lambda item: -item[0]):
        fingerprint = " ".join(words(source["snippet"]))
        if fingerprint in seen_content:
            continue
        seen_content.add(fingerprint)
        (additional if host in seen_hosts else preferred).append(source)
        seen_hosts.add(host)
    return (preferred + additional)[:limit]


def sentences(text: str) -> list[str]:
    lines = re.split(r"\n+|(?<!\b[A-Z]\.)(?<!Dr\.)(?<!Prof\.)(?<=[.!?])\s+(?=[A-Z0-9])", text.strip())
    return [line.strip(" \t•") for line in lines if line.strip(" \t•")]


def passages(text: str):
    """Exclude search-page headings, cut-off snippets and navigation text."""
    for line in sentences(text):
        if _BOILERPLATE.search(line) or not line[0].isalnum() or line[0].islower() or not line.endswith((".", "!", "。", "।")):
            continue
        if re.match(r"^(?:Over the next|At that time|In that year|This|These|Those|It|They|Their|Its)\b", line):
            continue
        if "..." in line or len(line) > 410 or not 6 <= len(line.split()) < SUMMARY_WORDS:
            continue
        yield line


def focus_sources(question: str, sources: list) -> list:
    """Select passages about the question from both snippets and extracted pages."""
    topic = terms(question)
    focused = []
    for source in sources:
        candidates = {}
        for field in ("snippet", "content"):
            for line in sentences(source.get(field, "")):
                line = re.sub(r"^(?:[-*•]\s+|\d+[.)]\s+)", "", line).strip()
                # Article footnotes use their own numbering, unrelated to AIPRA's links.
                line = re.sub(r"\s*\[\d+(?:\s*[,\-–]\s*\d+)*\]", "", line)
                if (_BOILERPLATE.search(line) or line.startswith(("#", "|", "http"))
                        or line.endswith("?") or len(line) > 650 or "..." in line):
                    continue
                keys = terms(line)
                coverage = len(keys & topic)
                if not keys or coverage < min(2, (len(topic) + 1) // 2):
                    continue
                if len(topic) >= 5 and coverage < 3 and len(keys - topic) < 4:
                    continue
                candidates[line] = (coverage, line.endswith("."), min(len(keys - topic), 12))
        if not candidates:
            continue
        ranked = sorted(candidates, key=candidates.get, reverse=True)[:6]
        if len(topic) >= 5 and candidates[ranked[0]][0] < 3:
            continue
        focused.append({**source, "snippet": ranked[0], "content": "\n".join(ranked)})
    return focused


_NUMBER = re.compile(r"\d+(?:[.,]\d+)*%?")
_NEGATION = re.compile(r"\b(?:not|no|never|cannot|without)\b|n't\b", re.I)


def supported_statements(answer: str, sources: list) -> list[str]:
    """Screen generated sentences against nearby evidence, including figures and polarity."""
    contexts = []
    for source in sources:
        lines = sentences(source["snippet"][:3200] + "\n" + source.get("content", "")[:1800])
        for line in lines:
            if line.endswith("?") or line.startswith("#"):
                continue
            contexts.append((terms(line), set(_NUMBER.findall(line)), bool(_NEGATION.search(line))))

    accepted = []
    for statement in sentences(answer):
        keys = terms(statement)
        numbers = set(_NUMBER.findall(statement))
        negative = bool(_NEGATION.search(statement))
        if not keys or len(statement.split()) > SUMMARY_WORDS or not statement.endswith((".", "!", "。", "।")):
            break
        if any(numbers <= figures and negative == neg and len(keys & tokens) >= max(min(2, len(keys)), len(keys) * 0.5)
               for tokens, figures, neg in contexts):
            accepted.append(statement)
        else:
            # Later sentences may refer back to a claim we couldn't support.
            break
    return accepted


def excerpt_answer(question: str, sources: list, limit: int, summary: str = "") -> dict | None:
    """Use complete, numbered quotations when no reliable synthesis is available."""
    topic = terms(question)
    excerpts = []
    ranked = []
    seen = [terms(summary)] if summary else []
    for index, source in enumerate(sources, 1):
        candidates = []
        for line in passages(source.get("content") or source["snippet"]):
            keys = terms(line)
            if not keys or (topic and not topic & keys):
                continue
            if summary and (len(keys & topic) < min(2, len(topic)) or len(keys - seen[0]) < 4):
                continue
            candidates.append((len(keys & topic), min(len(keys - topic), 10), line, keys))
        if candidates:
            ranked.append((*max(candidates, key=lambda item: item[:2]), index))
    for _, _, line, keys, index in sorted(ranked, key=lambda item: item[:2], reverse=True):
        if any(len(keys & prev) >= 0.7 * min(len(keys), len(prev)) for prev in seen):
            continue
        excerpts.append(f'“{line}” [{index}]')
        seen.append(keys)
        if len(excerpts) == limit + (0 if summary else 1):
            break
    if summary:
        return {"summary": summary, "findings": excerpts, "method": "search"}
    if excerpts:
        return {"summary": excerpts[0], "findings": excerpts[1:], "method": "excerpts"}
    return None


def researcher_subject(question: str) -> tuple[str, set[str]] | None:
    """Return the name and subject words for recognizable single-person questions."""
    match = _PERSON.search(question) or _POSSESSIVE.search(question) or _CONTRIBUTOR.search(question)
    if not match:
        return None
    name = re.sub(r"['’]s$", "", match["name"], flags=re.I)
    remainder = question[:match.start()] + " " + question[match.end():]
    topic = {w for w in words(remainder) if len(w) > 2 and w not in _STOP}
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

    candidates = []
    for line in passages(snippet):
        tokens = words(line)
        if last not in tokens:
            continue
        if topic and len(topic.intersection(tokens)) < min(2, len(topic)):
            continue
        if re.search(r"\b(no (?:credible |reliable |verified )?(?:evidence|record|information)|unverified|fictional|cannot verify)\b", line, re.I):
            continue
        direct = int(last in tokens) + int(bool(full_name.search(" ".join(tokens))))
        candidates.append((direct, min(len(set(tokens)), 28), line))
    return max(candidates)[2] if candidates else ""
