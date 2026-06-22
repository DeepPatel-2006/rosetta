"""Matches a proposed capability to an existing action by comparing words.

Before the profiler is allowed to invent a new action, we check whether the
proposal is really just an action we already have under a different name (for
example "find_products" really means "search"). If the words overlap enough, we
reuse the existing name instead of creating a near-duplicate.

This is deliberately simple (word overlap plus a string-similarity check) so it
needs no AI and no extra libraries.
"""
from __future__ import annotations

import difflib
import re

# Extra words that hint at each action.
SYNONYMS = {
    "search": {"search", "find", "query", "lookup", "results"},
    "lookup_item": {"item", "product", "detail", "details", "sku", "fetch", "view"},
    "list_items": {"list", "catalog", "catalogue", "browse", "category", "index", "all"},
    "get_details": {"details", "page", "article", "content", "read", "text"},
    "add_to_cart": {"cart", "basket", "buy", "add", "purchase"},
    "submit_form": {"submit", "form", "post", "send", "register", "login", "contact"},
}

# Common words to ignore when comparing.
STOP_WORDS = {
    "a", "an", "the", "of", "to", "by", "with", "over", "and", "or", "for",
    "in", "on", "set", "s", "site", "page", "from", "this", "that", "its",
}

WORD_PATTERN = re.compile(r"[a-z0-9]+")


def words_in(text):
    """Return the set of useful words in a piece of text."""
    result = set()
    for word in WORD_PATTERN.findall((text or "").lower()):
        if word not in STOP_WORDS and len(word) > 1:
            result.add(word)
    return result


def match_action(name, description, registry, vocab, threshold=0.45):
    """Find the best existing action for this proposal.

    Returns (action_name, score). If nothing scores high enough, action_name is
    None.
    """
    # If the name is already a real action, that's a perfect match.
    if name in registry:
        return name, 1.0

    proposal_words = words_in(name) | words_in(description)

    best_name = None
    best_score = 0.0

    for canonical in registry.names():
        spec = vocab.get(canonical, {})
        canonical_words = words_in(canonical)
        canonical_words = canonical_words | SYNONYMS.get(canonical, set())
        canonical_words = canonical_words | words_in(spec.get("description", ""))

        shared = proposal_words & canonical_words
        overlap = len(shared)

        if len(proposal_words) > 0:
            recall = overlap / len(proposal_words)
        else:
            recall = 0.0

        union = len(proposal_words | canonical_words)
        if union > 0:
            jaccard = overlap / union
        else:
            jaccard = 0.0

        name_similarity = difflib.SequenceMatcher(None, name.lower(), canonical).ratio()

        # Weight word overlap more than plain string similarity.
        score = 0.6 * recall + 0.25 * jaccard + 0.15 * name_similarity

        if score > best_score:
            best_score = score
            best_name = canonical

    if best_score >= threshold:
        return best_name, best_score
    return None, best_score
