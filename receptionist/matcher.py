"""Local nearest-example FAQ classifier. The response always comes from the playbook."""
from collections import Counter
import math
import re

# The words "send" and "share" express delivery preference, not the FAQ topic.
STOP = set("a an the i we you me my can could your are is do does to of when how for at from please will it us send share".split())


def tokens(text):
    return set(re.findall(r"\w+", text.casefold())) - STOP


class Matcher:
    def __init__(self, faqs):
        # Document frequency gives common studio terms less influence than distinctive words.
        self.examples = [(index, tokens(phrase)) for index, item in enumerate(faqs)
                         for phrase in item.get("examples", [])]
        counts = Counter(word for _, example in self.examples for word in example)
        self.weights = {word: (1 + math.log((1+len(self.examples))/(1+count)))**2
                        for word, count in counts.items()}

    def predict(self, query):
        terms = tokens(query)
        scores = {}
        def weight(words):
            return sum(self.weights.get(w, 5) for w in words)

        for index, example in self.examples:
            overlap = terms & example
            if len(overlap) < 2:
                continue
            score = weight(overlap) / math.sqrt(weight(terms) * weight(example))
            scores[index] = max(score, scores.get(index, 0))
        ranked = sorted(scores, key=scores.get, reverse=True)
        if not ranked or scores[ranked[0]] < .68:
            return None
        if len(ranked) > 1 and scores[ranked[0]] - scores[ranked[1]] < .12:
            return None
        return ranked[0]
