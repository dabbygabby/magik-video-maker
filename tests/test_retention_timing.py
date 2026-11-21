from reelgen.retention import ACRONYM_LETTER_WORDS as K, estimate_timing, spoken_words


def test_numbers_and_rupees():
    assert spoken_words("₹5,996") == 6
    assert spoken_words("₹1,499") == 6
    assert spoken_words("₹15,000") == 3
    assert spoken_words("₹1") == 2
    assert spoken_words("1,00,000") == 2
    assert spoken_words("100000") == 2
    assert spoken_words("10x") == 2
    assert spoken_words("50%") == 2


def test_acronyms_and_plain():
    assert spoken_words("UPI app") == 3 * K + 1
    assert spoken_words("AutoPay") == 1
    assert spoken_words("Rohan ne ₹1 bhara.") == 5
    assert spoken_words("") == 0
    assert spoken_words("...") == 0


def _dur(text):
    part = {"part": 1, "scenes": [{"id": "s1", "lines": [{"hinglish": text}]}]}
    rows, _ = estimate_timing(part, {})
    return rows[0]["end"] - rows[0]["start"]


def test_estimate_uses_spoken_words():
    assert _dur("har mahine ₹1,499 kat rahe the") > _dur("har mahine kat rahe the")
