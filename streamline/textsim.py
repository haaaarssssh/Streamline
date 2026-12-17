"""Text similarity ke chhote helpers: near-duplicate aur contamination check dono yahi use karte hain.
Koi ML ya vector DB nahi, bas words ka set banakar compare karte hain.
"""
import hashlib
import re


def words_list(text):
    # Text ko lowercase karke sirf letters/numbers/underscore wale words nikaalo.
    # Isse capital letters, extra spaces aur punctuation ka farq khatam ho jaata hai.
    return re.findall(r"[a-z0-9_]+", str(text).lower())


def tokens(text):
    # Set mein badal do taaki words ka order aur repeat matter na kare.
    return frozenset(words_list(text))


def jaccard(set_a, set_b):
    # Similarity = common words / total unique words. 1.0 = bilkul same, 0.0 = kuch common nahi.
    if len(set_a) == 0 and len(set_b) == 0:
        return 1.0
    common = len(set_a & set_b)
    total = len(set_a | set_b)
    return common / total


def normalized_hash(text):
    # Words ke order ke saath hash. Jo texts sirf case/spacing/punctuation mein alag hain,
    # unka hash same aayega.
    joined = " ".join(words_list(text))
    return hashlib.sha256(joined.encode()).hexdigest()
