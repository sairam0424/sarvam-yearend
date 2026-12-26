"""When does a word that speech to text heard count as the word in the line?

Yours to rewrite, like line_style.py. It is used for the "Check what I say" marks.

Both words arrive already tidied: lower case, no punctuation or apostrophes, and the two
ways of writing one Hindi, Malayalam or Punjabi sound made the same (see heard.py). A word
this function turns down is shown as not picked up, or as not checked if it holds a number
or came back in another script. Every extra thing you accept here can also hide a word
the person really did miss.
"""


def word_matches(expected: str, heard: str) -> bool:
    """`expected` is from the line, `heard` is what speech to text wrote."""
    # TODO(you): accept spellings that differ on paper but not out loud, such as
    # "practised" and "practiced", or "4" and "four".
    return expected == heard
