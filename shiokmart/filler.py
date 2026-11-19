"""One list of conversational filler words, used by both the allergy hand-off check (backend.route) and the
product search term (backend.product_query). A word here is never part of a product name; a test checks that
against the catalog, so adding a word that is in a name fails the build.

Urgency words ("serious", "reply", "fast") were added so that a plain allergy question with urgency still reaches
the label answer (founder reply, 17 Nov, point 5: urgency is not a reaction report).
"""

SHARED_FILLER = frozenset({
    # politeness and hedging
    "pls", "please", "plz", "check", "properly", "sia", "lah", "leh", "ah", "one",
    # urgency (a reason to answer quickly, not a reason to hand over)
    "serious", "seriously", "urgent", "urgently", "asap", "fast", "quick", "quickly", "soon", "reply", "respond",
    # the customer talking about themselves
    "got", "anot", "only", "my", "kid", "son", "daughter", "me", "i", "im",
    # allergy words that are not part of a product name
    "safe", "allergic", "allergy",
    # greetings and halal wording that is a question, not a product name ("got pork or not")
    "hi", "hello", "not", "pork", "halal",
    # question glue
    "have", "has", "does", "do", "is", "in", "it", "the", "a", "contain", "contains",
})
