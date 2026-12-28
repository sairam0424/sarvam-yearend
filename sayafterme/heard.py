"""Which words of a line speech to text picked up when the person said it.

This is a word match, not a pronunciation score. Speech to text often writes the right
word for one that was said badly, and two spellings of a word are not a mistake, so
whatever cannot be compared fairly is left unmarked.
"""

import re
import unicodedata
from difflib import SequenceMatcher

from .word_match import word_matches

APOSTROPHES = "'\u2018\u2019"
ANUSVARA = "\u0902"

# Two ways of writing the same thing. Each has a case in tests/test_sayback.py.
_SAME_SPELLING = str.maketrans(
    {
        "\u200c": None,  # zero-width non-joiner
        "\u200d": None,  # zero-width joiner
        "\u093c": None,  # Devanagari nukta, often left out
        "\u0901": ANUSVARA,  # Devanagari chandrabindu
        "\u0a70": "\u0a02",  # Gurmukhi tippi and bindi
        "\u09c0": "\u09bf",  # Bengali long and short i sound the same
        "\u09c2": "\u09c1",  # Bengali long and short u sound the same
        "\u0d7a": "\u0d23\u0d4d",  # Malayalam chillu letters: consonant and virama
        "\u0d7b": "\u0d28\u0d4d",
        "\u0d7c": "\u0d30\u0d4d",
        "\u0d7d": "\u0d32\u0d4d",
        "\u0d7e": "\u0d33\u0d4d",
        "\u0d7f": "\u0d15\u0d4d",
        **dict.fromkeys(APOSTROPHES),
    }
)
# A Devanagari nasal before a consonant of its own group is also written as anusvara.
_NASAL_GROUPS = {
    "\u0919": "\u0915\u0916\u0917\u0918",
    "\u091e": "\u091a\u091b\u091c\u091d",
    "\u0923": "\u091f\u0920\u0921\u0922",
    "\u0928": "\u0924\u0925\u0926\u0927",
    "\u092e": "\u092a\u092b\u092c\u092d",
}
_HALF_NASAL = re.compile(
    "|".join(f"{nasal}\u094d(?=[{group}])" for nasal, group in _NASAL_GROUPS.items())
)
# Inside a Devanagari word, "ye" and "yi" are also written as plain "e" and "i".
_YA_GLIDE = re.compile("(?<=[\u0900-\u097f])\u092f([\u0940\u0947])")
_PLAIN_VOWELS = {"\u0940": "\u0908", "\u0947": "\u090f"}
# A comma that groups the digits of one number, and a mark that is part of one.
_DIGIT_COMMA = re.compile(r"(?<=\d),(?=\d\d)")
_NUMBER_POINT = re.compile(r"(?<=\d)[.:](?=\d)")
# How many words of the line and how many heard words may be paired at once: one for
# one, one heard in two parts, or two heard as one.
_PAIRINGS = ((1, 1), (1, 2), (2, 1))
# Sharing this much of their letters, two longer words are one word spelled two ways.
# Short words one vowel apart are usually two different words.
_CLOSE_SPELLING = 0.8
_CLOSE_LENGTH = 4
# "U.P.I." is one word, and an apostrophe between letters makes a short form.
_INITIALS = re.compile(r"\b(?:[a-z]\.){2,}")
_SHORT_FORM = re.compile(f"[^\\W\\d_][{APOSTROPHES}][^\\W\\d_]")


# A silence this long between two words is one a viewer notices.
LONG_PAUSE_S = 1.2
# Sounds and habit phrases people add while speaking. One that the line itself has is
# counted only for the times it was said again.
FILLERS = (
    "um", "umm", "uh", "uhh", "uhm", "er", "erm", "hmm",
    "you know", "i mean", "like", "basically", "actually",
    "उम", "उम्म", "अं", "अ", "हम्म", "मतलब",
)


def transcribe_mode(line: str) -> str:
    """Which of Sarvam's ways of writing speech down compares best with this line.

    "verbatim" writes numbers as the words that were said, which is how lines usually
    spell them; a line that has digits needs them written as digits.
    """
    return "transcribe" if any(char.isdigit() for char in line) else "verbatim"


def _has_letter_or_number(word: str) -> bool:
    return any(unicodedata.category(char)[0] in "LN" for char in word)


def _words_in(text: str) -> list:
    """The words, tidied for comparing. Python's \\w would cut Indian words apart."""
    text = unicodedata.normalize("NFC", text).casefold().translate(_SAME_SPELLING)
    text = _HALF_NASAL.sub(ANUSVARA, text)
    text = _YA_GLIDE.sub(lambda match: _PLAIN_VOWELS[match[1]], text)
    text = _DIGIT_COMMA.sub("", text)
    text = _INITIALS.sub(lambda match: match[0].replace(".", ""), text)
    points = {match.start() for match in _NUMBER_POINT.finditer(text)}
    kept = []
    for place, char in enumerate(text):
        kind = unicodedata.category(char)
        if kind == "Nd":
            kept.append(str(unicodedata.decimal(char)))
        else:
            kept.append(char if kind[0] in "LMN" or place in points else " ")
    return [word for word in "".join(kept).split() if _has_letter_or_number(word)]


def _pair(expected: list, said: list) -> dict:
    """Pair words of the line with words heard, in order, as many as can be.

    Returns {position in expected: positions in said}.
    """
    rows, columns = len(expected), len(said)
    best = [[0] * (columns + 1) for _ in range(rows + 1)]
    move = [[None] * (columns + 1) for _ in range(rows + 1)]
    for row in range(rows, -1, -1):
        for column in range(columns, -1, -1):
            options = [
                (best[row + mine][column + theirs] + mine, mine, theirs)
                for mine, theirs in _PAIRINGS
                if row + mine <= rows
                and column + theirs <= columns
                and word_matches(
                    "".join(expected[row : row + mine]),
                    "".join(said[column : column + theirs]),
                )
            ]
            if row < rows:
                options.append((best[row + 1][column], 1, 0))
            if column < columns:
                options.append((best[row][column + 1], 0, 1))
            if options:
                # max keeps the first of equals, so a pairing wins over a skip.
                score, *chosen = max(options, key=lambda option: option[0])
                best[row][column], move[row][column] = score, chosen

    pairs = {}
    row = column = 0
    while move[row][column]:
        mine, theirs = move[row][column]
        if mine and theirs:
            for offset in range(mine):
                pairs[row + offset] = range(column, column + theirs)
        row, column = row + mine, column + theirs
    return pairs


def _scripts(text: str) -> set:
    return {unicodedata.name(char, "?").split()[0] for char in text if char.isalpha()}


def _is_short_form(text: str) -> bool:
    return bool(_SHORT_FORM.search(text))


def _cannot_compare(word: str, heard_instead: str) -> bool:
    """A number, or another script: a difference in writing, not proof of a miss."""
    if any(char.isdigit() for char in word + heard_instead):
        return True
    mine, theirs = _scripts(word), _scripts(heard_instead)
    return bool(mine and theirs and not mine & theirs)


def _spelled_almost_alike(word: str, heard_instead: list) -> bool:
    """Indian words are often written more than one way. English is held to its spelling."""
    if "LATIN" in _scripts(word):
        return False
    return any(
        min(len(word), len(other)) >= _CLOSE_LENGTH
        and SequenceMatcher(None, word, other).ratio() >= _CLOSE_SPELLING
        for other in heard_instead
    )


def _mark(position: int, word: str, shown: str, total: int, said: list, pairs: dict,
          short_forms: set):
    """True if picked up, False if not, None if it cannot be told."""
    if position in pairs:
        return True
    earlier = max((at for at in pairs if at < position), default=-1)
    later = min((at for at in pairs if at > position), default=total)
    after = pairs[earlier][-1] + 1 if earlier >= 0 else 0
    before = pairs[later][0] if later < total else len(said)
    between = said[after:before]
    if not between:
        return False  # nothing at all was heard in its place
    if _is_short_form(shown) or any(char.isdigit() for char in word):
        return None  # the line's own word may have been written out another way
    odd = sum(other in short_forms or _cannot_compare(word, other) for other in between)
    # One such word can stand for two of the line's, as "i'm" does, but not for more.
    if odd and later - earlier - 1 <= odd + 1:
        return None
    return None if _spelled_almost_alike(word, between) else False


def compare(line: str, transcript: str) -> dict:
    """Mark each word of `line` against `transcript`.

    Returns {"caught": bool, "words": [[word as written, True | False | None], ...]}.
    With fewer than a third of the words matching, nothing is marked: that was silence,
    noise or some other sentence, not this line with mistakes.
    """
    shown = line.split()
    expected = [
        (place, word) for place, text in enumerate(shown) for word in _words_in(text)
    ]
    said = _words_in(transcript)
    # Heard words such as "i'm", which may stand for two words of the line.
    short_forms = {
        word
        for chunk in transcript.split()
        if _is_short_form(chunk)
        for word in _words_in(chunk)
    }
    pairs = _pair([word for _, word in expected], said)
    marks = [
        _mark(position, word, shown[place], len(expected), said, pairs, short_forms)
        for position, (place, word) in enumerate(expected)
    ]
    checked = [mark for mark in marks if mark is not None]
    caught = bool(checked) and sum(checked) * 3 >= len(checked)

    words = []
    for place, text in enumerate(shown):
        own = [mark for (at, _), mark in zip(expected, marks) if at == place]
        if not caught or not own:
            verdict = None
        elif False in own:
            verdict = False
        else:
            verdict = True if all(own) else None
        words.append([text, verdict])
    return {"caught": caught, "words": words}


def _times(phrase: list, words: list) -> int:
    size = len(phrase)
    return sum(words[at : at + size] == phrase for at in range(len(words) - size + 1))


def _length(words: tuple) -> float:
    first, last = words[0][1], words[-1][2]
    return 0 if first is None or last is None else round(last - first, 2)


def delivery(line: str, words: tuple):
    """How `line` was said, from the times of the words heard: its length, its long pauses
    and the fillers added to it. None without the times of at least two words.

    `words` is ((word, start, end), ...) in seconds, in the order they were said. A time
    may be None; then no pause is read into it, and "seconds" is 0 if an end is unknown.
    """
    if len(words) < 2:
        return None
    gaps = [
        start - end
        for (_, _, end), (_, start, _) in zip(words, words[1:])
        if start is not None and end is not None
    ]
    pauses = [gap for gap in gaps if gap >= LONG_PAUSE_S]
    said = [word for text, _, _ in words for word in _words_in(text)]
    own = _words_in(line)
    fillers = {}
    for filler in FILLERS:
        phrase = _words_in(filler)
        added = _times(phrase, said) - _times(phrase, own)
        if added > 0:
            fillers = {**fillers, filler: added}
    return {
        "seconds": _length(words),
        "pauses": len(pauses),
        "longest_pause": round(max(pauses), 1) if pauses else 0,
        "fillers": fillers,
    }
