"""What the program looks for in an answer before showing it. Instructions lower these mistakes, but never to zero."""

import re

# No word may be in both languages: "no" was, and an answer in English to a question in Spanish went unnoticed. "Las" is
# out because it is in the names of places.
_SPANISH = re.compile(
    r"\b(?:el|la|los|de|del|que|qué|en|por|para|con|una?|es|está|están|ha|han|hay|se|lo|le|y|ya|su|sus|sin|más|al|como"
    r"|pero|día|días|quién|tiene)\b|[¿¡]"
)
_ENGLISH = re.compile(
    r"\b(?:the|of|that|is|are|has|have|not|and|to|for|with|an|it|was|were|what|who|how|did|does|in|on|at|there|they"
    r"|their|this|from|days?)\b"
)

# In the two languages this has been tried in.
_PROPOSALS = re.compile(r"propuest|propos|bot[óo]n|button|para que l[oa]s? apruebe|for you to approve", re.IGNORECASE)
_HOW_MANY = re.compile(r"\b(\d{1,3})\W{1,4}(?:propuesta|proposal)", re.IGNORECASE)
_CODES = re.compile(
    r"\bc[óo]digos?\b|\bcodes?\b"
    r"|\bidentificador(?:es)?\b|\bidentifiers?\b|\bn[úu]meros? E\b",
    re.IGNORECASE,
)
# What the program calls a request, a proposal or an action, such as A7, P1 or ask_clock_out.
_REFERENCES = re.compile(r"\b(?:[AP]\d{1,3}|[a-z]+(?:_[a-z]+)+)\b")

_PEOPLE = re.compile(r"\bE\d+\b")

# An offer or a denial is not an announcement: "I can prepare a proposal", "no he registrado ninguna propuesta".
_NOT_ANNOUNCED = re.compile(
    r"\b(?:puedo|podría|quier[ea]s?|ningun[ao]|no (?:he|hay|se|puedo|es|hace)|sin (?:una )?propuesta)\b"
    r"|\b(?:can|could|would|want|none|no proposals?|(?:have|has) not|(?:haven|hasn|can)'t)\b",
    re.IGNORECASE,
)

# The draft is thrown away and never shown to the model: when it saw it, it answered the program instead of the person.
REVIEW = (
    "A draft of your answer was discarded, and nobody has read it. {problems} Answer the person's last message in "
    "full, without mentioning the draft."
)


def objections(question: str, text: str, *, proposals: int, seen: str) -> str | None:
    """Look for mistakes that code can recognise.

    Args:
        question (str): What the person wrote.
        text (str): What the model is about to answer.
        proposals (int): How many proposals the conversation has had, decided or not.
        seen (str): Everything the model has read in the conversation.

    Returns:
        str | None: What to tell the model, or None if there is nothing to object to.
    """
    problems = []
    announced = max((int(number) for number in _HOW_MANY.findall(text)), default=0)
    if announced > proposals or (not proposals and _announces_proposals(text)):
        problems.append(
            f"It announced proposals, but {proposals or 'none'} recorded so far. If something has to be proposed, "
            "record it now with propose_action. If not, do not talk about proposals."
        )
    if any(pattern.search(text) and not pattern.search(question) for pattern in (_CODES, _REFERENCES)):
        problems.append(
            "It talked about codes or identifiers, or used one such as A7 or ask_clock_out. The reader sees names and "
            "dates, and does not know what those are."
        )
    if unknown := unknown_people(text, seen):
        problems.append(f"It named people who are not in anything you have read: {', '.join(unknown)}.")
    asked_in, answered_in = language(question), language(text)
    if asked_in and answered_in and asked_in != answered_in:
        problems.append(f"The person writes in {asked_in} and it was in {answered_in}.")
    return REVIEW.format(problems=" ".join(problems)) if problems else None


def unknown_people(text: str, seen: str) -> list[str]:
    """Find codes the model made up. With its name back, a made-up code becomes a real person."""
    return sorted(set(_PEOPLE.findall(text)) - set(_PEOPLE.findall(seen)))


def objections_to_a_reason(question: str, reason: str) -> str | None:
    """Look for the same mistakes in the reason of a proposal. Its message may be in the employee's language.

    Args:
        question (str): What the person wrote last.
        reason (str): Why the model proposes something, which the person reads.

    Returns:
        str | None: What to tell the model, or None if there is nothing to object to.
    """
    if _REFERENCES.search(reason):
        return "Do not write references such as A7 or ask_clock_out in the reason. Tell a request by its dates."
    asked_in, written_in = language(question), language(reason)
    if asked_in and written_in and asked_in != written_in:
        return f"The person writes in {asked_in}. Write the reason in {asked_in} too."
    return None


def _announces_proposals(text: str) -> bool:
    """Tell whether any sentence says that there are proposals."""
    sentences = re.split(r"[.;:\n?!]+", text)
    return any(_PROPOSALS.search(sentence) and not _NOT_ANNOUNCED.search(sentence) for sentence in sentences)


def language(text: str) -> str | None:
    """Tell Spanish from English by the small words, which no name or figure can imitate. None if there are too few."""
    text = text.lower()
    spanish, english = len(_SPANISH.findall(text)), len(_ENGLISH.findall(text))
    if spanish == english:
        return None
    return "Spanish" if spanish > english else "English"
