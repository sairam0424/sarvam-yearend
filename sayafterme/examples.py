"""Four ready-made lines, for someone who wants to try the app before talking.

Written by hand. The Hindi lines take no gender, so that anyone can say them.
"""

EXAMPLES = {
    "hi-IN": (
        "आज सुबह पार्क में टहलना बहुत अच्छा लगा।",
        "वहाँ बहुत सारे रंग-बिरंगे पक्षी दिखे।",
        "फिर घर आकर गरम चाय और नाश्ता किया।",
        "आपका आज का दिन कैसा रहा?",
    ),
    "en-IN": (
        "This morning I went for a walk in the park.",
        "I saw so many colourful birds there.",
        "Then I came home and made hot tea.",
        "How was your day today?",
    ),
}

# "What it means" is offered in the other language of the two.
MEANINGS_IN = {"hi-IN": "en-IN", "en-IN": "hi-IN"}
