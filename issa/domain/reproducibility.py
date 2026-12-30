import json
import random
import unicodedata


def dump(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def rng(*key):
    return random.Random(dump(key))


def normalized(text):
    return "".join(unicodedata.normalize("NFKC", text).split())
