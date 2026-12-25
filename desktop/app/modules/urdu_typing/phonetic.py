"""Phonetic Urdu typing: Roman keys map to Urdu letters (close to the common phonetic layout),
so operators without an Urdu keyboard can type applications and forms."""
from __future__ import annotations

KEYMAP = {
    "a": "ا", "A": "آ", "b": "ب", "B": "ب", "p": "پ", "t": "ت", "T": "ٹ", "c": "چ", "C": "ث",
    "j": "ج", "J": "ض", "H": "ح", "x": "ش", "X": "ژ", "d": "د", "D": "ڈ", "z": "ز", "Z": "ذ",
    "r": "ر", "R": "ڑ", "s": "س", "S": "ص", "f": "ف", "q": "ق", "k": "ک", "K": "خ", "g": "گ",
    "G": "غ", "l": "ل", "L": "ل", "m": "م", "M": "م", "n": "ن", "N": "ں", "w": "و", "W": "ؤ",
    "h": "ہ", "y": "ی", "Y": "ئ", "e": "ع", "E": "ٰ", "i": "ے", "I": "ِ", "o": "ۃ", "O": "ٗ",
    "u": "ء", "U": "ُ", "v": "ط", "V": "ظ", "F": "ٔ", "P": "ھ", "Q": "ْ",
    ",": "،", ".": "۔", "?": "؟", ";": "؛",
    "0": "۰", "1": "۱", "2": "۲", "3": "۳", "4": "۴", "5": "۵", "6": "۶", "7": "۷", "8": "۸", "9": "۹",
}
SINDHI_EXTRA = {"T": "ٽ", "D": "ڊ", "g": "گ", "G": "ڳ", "j": "ج", "J": "ڄ", "b": "ب", "B": "ٻ",
                "c": "چ", "C": "ڇ", "k": "ڪ", "K": "ک", "n": "ن", "N": "ڻ", "R": "ڙ", "h": "ه"}


def map_char(ch: str, lang: str = "ur", latin_digits: bool = True) -> str:
    if latin_digits and ch.isdigit():
        return ch
    if lang == "sd" and ch in SINDHI_EXTRA:
        return SINDHI_EXTRA[ch]
    return KEYMAP.get(ch, ch)


def transliterate(text: str, lang: str = "ur", latin_digits: bool = True) -> str:
    return "".join(map_char(c, lang, latin_digits) for c in text)
