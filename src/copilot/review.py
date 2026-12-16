"""What the program looks for in an answer before showing it. Instructions lower these mistakes, but never to zero."""

import re

_SPANISH = re.compile(r"\b(?:el|la|los|de|del|que|qué|en|no|por|para|con|una?|es|está|ha|se|lo|le|y|ya|su)\b|[¿¡]")
_ENGLISH = re.compile(r"\b(?:the|of|that|is|has|have|not|and|to|for|with|an|it|was|what|who|how|did|in)\b")

# In the two languages this has been tried in.
_PROPOSALS = re.compile(r"propuest|propos|bot[óo]n|button|para que l[oa]s? apruebe|for you to approve", re.IGNORECASE)
_HOW_MANY = re.compile(r"\b(\d{1,3})\W{1,4}(?:propuesta|proposal)", re.IGNORECASE)
_CODES = re.compile(r"\bc[óo]digos?\b|\bcodes?\b|\bidentificador(?:es)?\b|\bidentifiers?\b", re.IGNORECASE)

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


def objections(question: str, text: str, *, proposals: int) -> str | None:
    """Look for mistakes that code can recognise.

    Args:
        question (str): What the person wrote.
        text (str): What the model is about to answer.
        proposals (int): How many proposals the conversation has had, decided or not.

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
    if _CODES.search(text) and not _CODES.search(question):
        problems.append("It talked about codes or identifiers. The reader sees names and does not know what those are.")
    asked_in, answered_in = language(question), language(text)
    if asked_in and answered_in and asked_in != answered_in:
        problems.append(f"The person writes in {asked_in} and it was in {answered_in}.")
    return REVIEW.format(problems=" ".join(problems)) if problems else None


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
