"""Read player counts from producer messages before trusting tool arguments."""

import re
from fractions import Fraction

SCALE = r"(?:[km]|\s+(?:thousand|million))"
GROUPED = r"(?:\d{1,3}(?:,\d{3})+|\d{1,3}(?:\.\d{3})+)"
NUMBER = rf"[+-]?(?:(?:\d+(?:\.\d+)?|\d{{1,3}}(?:,\d{{3}})+){SCALE}|{GROUPED}|\d+)"
NUMBER_END = r"(?!\w|[.,:]\d)"
TOKEN = rf"(?<![\w.+,\-:])({NUMBER}){NUMBER_END}"
BEFORE_PLAYERS = re.compile(
    rf"{TOKEN}\s+(?:(?:active|eligible)\s+)*players?\b",
    re.IGNORECASE,
)
AFTER_AUDIENCE = re.compile(
    rf"\b(?:eligible (?:players?|audience)|player count|audience(?: size)?)"
    rf"(?:\s*[:=]\s*|\s+(?:(?:of|is)\s+)?)({NUMBER}){NUMBER_END}",
    re.IGNORECASE,
)
BARE_COUNT = re.compile(rf"(?:it(?:['’]s| is)\s+)?({NUMBER})[.!?]?", re.IGNORECASE)
COUNT_TOKEN = re.compile(TOKEN, re.IGNORECASE)
AUDIENCE_CONTEXT = re.compile(r"\b(?:eligible|audience|players?|people|members?|accounts?|users?)\b", re.I)
COUNT_CONTEXT = re.compile(r"\b(?:eligible|count|size|total|totals|comprises|consists of)\b", re.I)
OTHER_QUANTITY = re.compile(
    r"\b(?:gems?|budget|coins?|hours?|minutes?|days?|weeks?|percent|per|levels?|"
    r"points?|ranks?|ids?|ineligible|not|except|excluding|"
    r"january|february|march|april|may|june|july|august|september|october|november|december)\b|[%$:€/]",
    re.I,
)
ASKS_FOR_COUNT = re.compile(
    r"\b(?:how many (?:eligible |active )?players|number of (?:eligible |active )?players|"
    r"(?:eligible )?player count|audience size|how many (?:are|will be) eligible)\b",
    re.IGNORECASE,
)


def normalized_counts(values):
    counts = set()
    for value in values:
        number = value.lower().replace(",", "")
        if len(number) > 32:
            continue
        for suffix, multiplier in (("thousand", 1000), ("million", 1000000), ("k", 1000), ("m", 1000000)):
            if number.endswith(suffix):
                scaled = Fraction(number.removesuffix(suffix).strip()) * multiplier
                if scaled.denominator == 1:
                    counts.add(scaled.numerator)
                break
        else:
            counts.add(int(number.replace(".", "")))
    return counts


def player_counts(message, *, allow_bare=False):
    """Return explicitly stated counts, including zero or negative inputs."""
    values = BEFORE_PLAYERS.findall(message) + AFTER_AUDIENCE.findall(message)
    if allow_bare and (bare := BARE_COUNT.fullmatch(message.strip())):
        values.append(bare[1])
    return normalized_counts(values)


def grounded_model_count(message, proposed):
    """Corroborate a model interpretation in the producer's audience-related wording."""
    if type(proposed) is not int or proposed <= 0:
        return False
    candidates = []
    for clause in re.split(r"[;!?\n]|[.,](?!\d)", message):
        if AUDIENCE_CONTEXT.search(clause) and COUNT_CONTEXT.search(clause) and not OTHER_QUANTITY.search(clause):
            candidates.extend(COUNT_TOKEN.findall(clause))
    return normalized_counts(candidates) == {proposed}
