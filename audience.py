"""Read player counts from producer messages before trusting tool arguments."""

import re

NUMBER = r"[+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:[km]|\s+(?:thousand|million))?"
BEFORE_PLAYERS = re.compile(
    rf"(?<![\w.+,\-])({NUMBER})(?![\w.,])\s+(?:eligible\s+)?players?\b",
    re.IGNORECASE,
)
AFTER_AUDIENCE = re.compile(
    rf"\b(?:eligible (?:players?|audience)|player count|audience(?: size)?)"
    rf"(?:\s*[:=]\s*|\s+(?:(?:of|is)\s+)?)(?<![\w.+,\-])({NUMBER})(?!\w|[.,]\d)",
    re.IGNORECASE,
)
BARE_COUNT = re.compile(rf"({NUMBER})[.!]?", re.IGNORECASE)
ASKS_FOR_COUNT = re.compile(
    r"\b(?:how many (?:eligible )?players|number of (?:eligible )?players|eligible player count|audience size)\b",
    re.IGNORECASE,
)


def player_counts(message, *, allow_bare=False):
    """Return explicitly stated counts, including zero or negative inputs."""
    values = BEFORE_PLAYERS.findall(message) + AFTER_AUDIENCE.findall(message)
    if allow_bare and (bare := BARE_COUNT.fullmatch(message.strip())):
        values.append(bare[1])
    counts = set()
    for value in values:
        number = value.lower().replace(",", "")
        for suffix, multiplier in (("thousand", 1000), ("million", 1000000), ("k", 1000), ("m", 1000000)):
            if number.endswith(suffix):
                counts.add(int(number.removesuffix(suffix)) * multiplier)
                break
        else:
            counts.add(int(number))
    return counts
