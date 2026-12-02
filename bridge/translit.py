import re

_ph = None

LETTERS = {
    "a": "эй", "b": "би", "c": "си", "d": "ди", "e": "и", "f": "эф", "g": "джи", "h": "эйч", "i": "ай",
    "j": "джей", "k": "кей", "l": "эл", "m": "эм", "n": "эн", "o": "оу", "p": "пи", "q": "кью", "r": "ар",
    "s": "эс", "t": "ти", "u": "ю", "v": "ви", "w": "дабл ю", "x": "экс", "y": "уай", "z": "зед",
}

TOKENS = [
    ("ŋk", "нк"), ("ŋg", "нг"), ("ᵻ", "и"), ("ɨ", "и"), ("ʉ", "у"),
    ("tʃ", "ч"), ("dʒ", "дж"), ("aɪ", "ай"), ("aʊ", "ау"), ("eɪ", "эй"), ("oʊ", "оу"), ("ɔɪ", "ой"),
    ("ɪə", "иэ"), ("ɛə", "эр"), ("ʊə", "уэр"), ("ɑː", "а"), ("ɔː", "о"), ("uː", "у"), ("iː", "и"),
    ("ɜː", "ер"), ("ɚ", "ер"), ("ɝ", "ер"), ("ɐ", "а"), ("æ", "э"), ("ʌ", "а"), ("ə", "е"), ("ɪ", "и"),
    ("ɛ", "э"), ("e", "э"), ("ɑ", "а"), ("ɒ", "о"), ("ɔ", "о"), ("ʊ", "у"), ("i", "и"), ("u", "у"),
    ("a", "а"), ("o", "о"), ("ɾ", "т"), ("ɹ", "р"), ("r", "р"), ("ɫ", "л"), ("l", "л"), ("ŋ", "нг"),
    ("n", "н"), ("m", "м"), ("ɡ", "г"), ("g", "г"), ("θ", "с"), ("ð", "з"), ("ʃ", "ш"), ("ʒ", "ж"),
    ("h", "х"), ("j", "й"), ("w", "в"), ("p", "п"), ("b", "б"), ("t", "т"), ("d", "д"), ("k", "к"),
    ("f", "ф"), ("v", "в"), ("s", "с"), ("z", "з"), ("x", "х"),
]
SKIP = set("ːˑ͡ʰ̩̃ʔ ̯ʲ")
VOWELS = set("аеёиоуыэюя")
LATIN = re.compile(r"[A-Za-z][A-Za-z0-9_.\-']*(?:[ ]+[A-Za-z][A-Za-z0-9_.\-']*)*")


def _phonemizer():
    global _ph
    if _ph is None:
        from piper.phonemize_espeak import EspeakPhonemizer

        _ph = EspeakPhonemizer()
    return _ph


def ipa_to_ru(ipa):
    out, i, stress = [], 0, False
    while i < len(ipa):
        ch = ipa[i]
        if ch == "ˈ":
            stress = True
            i += 1
            continue
        if ch in "ˌ" or ch in SKIP:
            i += 1
            continue
        for src, dst in TOKENS:
            if ipa.startswith(src, i):
                if stress and dst[0] in VOWELS:
                    dst = "+" + dst
                    stress = False
                out.append(dst)
                i += len(src)
                break
        else:
            out.append(ch if ch.isalnum() or ch == " " else "")
            i += 1
    return "".join(out)


def word_to_ru(word):
    if len(word) > 1 and word.isupper() and len(word) <= 5:
        return " ".join(LETTERS.get(c.lower(), c) for c in word)
    if word.isdigit():
        return word
    sents = _phonemizer().phonemize("en-us", word)
    ipa = "".join("".join(s) for s in sents)
    return ipa_to_ru(ipa)


def run_to_ru(run):
    run = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", run)
    run = re.sub(r"[_\-]+", " ", run).strip(" .")
    return " ".join(word_to_ru(w) for w in run.split())


def _card(s):
    from num2words import num2words

    if len(s) > 12 or (len(s) > 1 and s[0] == "0"):
        return " ".join(num2words(int(c), lang="ru") for c in s)
    return num2words(int(s), lang="ru")


def _plural(n, forms):
    n = abs(int(n)) % 100
    if 11 <= n <= 14:
        return forms[2]
    return forms[{1: 0, 2: 1, 3: 1, 4: 1}.get(n % 10, 2)]


def numbers_to_words(text):
    from num2words import num2words

    def dotted(m):
        return " точка ".join(_card(p) for p in m.group().split("."))

    def clock(m):
        h, mm = m.group(1), m.group(2)
        return _card(h) + " " + (("ноль " + _card(mm[1])) if mm[0] == "0" and mm != "00" else _card(mm) if mm != "00" else "ровно")

    def percent(m):
        ip, fp = m.group(1), m.group(2)
        if fp:
            return f"{_card(ip)} запятая {_card(fp)} процента"
        return f"{_card(ip)} {_plural(ip, ('процент', 'процента', 'процентов'))}"

    def decimal(m):
        return f"{_card(m.group(1))} запятая {_card(m.group(2))}"

    def ordinal(m):
        return num2words(int(m.group(1)), lang="ru", to="ordinal")

    def integer(m):
        w = _card(m.group())
        return re.sub(r"^одна тысяча", "тысяча", w)

    text = re.sub(r"(?<![\w.])\d+(?:\.\d+){2,}(?![\w])", dotted, text)
    text = re.sub(r"(?<![\w:])(\d{1,2}):(\d{2})(?![\w:])", clock, text)
    text = re.sub(r"(?<![\w])(\d+)(?:[.,](\d+))?\s*%", percent, text)
    text = re.sub(r"(?<![\w])(\d+)-й(?![\w])", ordinal, text)
    text = re.sub(r"(?<![\w.])(\d+),(\d+)(?![\w])", decimal, text)
    text = re.sub(r"(?<![\w.])(\d+)\.(\d+)(?![\w.])", lambda m: f"{_card(m.group(1))} точка {_card(m.group(2))}", text)
    text = re.sub(r"(?<![\w])\d+(?![\w])", integer, text)
    return text


def normalize(text, numbers=True):
    def repl(m):
        tail = "." if m.group().rstrip().endswith(".") else ""
        return run_to_ru(m.group()) + tail

    if numbers:
        try:
            text = numbers_to_words(text)
        except Exception as e:
            print("number normalization failed:", repr(e), flush=True)
    return LATIN.sub(repl, text)
