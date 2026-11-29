"""The 'is this really Hindi script?' check that guards the Hindi voice.
Real sentences from testing. See BUG-003, BUG-003b and BUG-015 in docs/BUG_LOG.md."""
import pytest

from app.ai import is_devanagari

GOOD = [
    "Riddhi Siddhi Tower के main gate से अंदर आओ, फिर right लो।",   # BUG-015: long English names
    "Riddhi Siddhi Tower से अंदर आकर दाएँ ले जाइए।",
    "Station Road पर आएँ, Maximal shop के पास से सीधे आएँ।",
    "आप Gate के अंदर B wing में हैं, लिफ़्ट से तीसरी मंज़िल जाएँ, फ्लैट 302 है।",
    "सीधे आगे जाइए, आपको Navrang Hotel दिखेगा।",
]
BAD = [
    "Gate ke andar B wing, lift se teesri मंज़िल जाएँ।",   # BUG-003b: half Roman
    "Navrang Hotel ke aage jaiye।",                        # BUG-003: Roman + danda
    "Riddhi Siddhi Tower ke main gate se andar aao, phir right lo",
    "",
]


@pytest.mark.parametrize("text", GOOD)
def test_accepts_hindi_with_english_names(text):
    assert is_devanagari(text)


@pytest.mark.parametrize("text", BAD)
def test_rejects_roman_hindi(text):
    assert not is_devanagari(text)
