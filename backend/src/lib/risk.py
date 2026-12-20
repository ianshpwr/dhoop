"""Deterministic safety floor (PRD section 15).

Runs AFTER the LLM. It can only raise the risk level, never lower it.
Matching works on Devanagari and romanized (Hinglish) words, case-insensitive.
"""
import re
import unicodedata

LEVELS = ["green", "amber", "red"]

# Words are matched at the start of a token (so "angithi" also catches "angithiyan"),
# except EXACT terms which must match a whole token (short words that would
# otherwise match inside unrelated words, e.g. "so" in "sofa", "gir" in "girl").
COMBUSTION = [
    "angithi", "angeethi", "angiti", "sigri", "sigdi", "koyla", "koyle", "brazier",
    "heater", "blower", "charcoal", "coal",
    "अंगीठी", "अँगीठी", "अंगिठी", "सिगड़ी", "कोयला", "कोयले", "हीटर", "ब्लोअर", "ब्लोवर",
]
CLOSED = [
    "band", "bandh", "closed", "khidki", "window", "raat bhar", "raatbhar", "night long",
    "overnight", "so", "sleep", "sota", "soya", "soye", "sote", "sone", "soti", "soun",
    "बंद", "खिड़की", "रात भर", "रातभर", "सो", "सोती", "सोता", "सोते", "सोने", "सोऊं", "सोऊँ",
]
SYMPTOMS = [
    "chakkar", "sir dard", "sar dard", "sirdard", "sardard", "ulti", "saans", "sans",
    "seene", "seena", "gir", "gira", "giri", "girna", "girne",
    "dizzy", "dizziness", "headache", "vomit", "nausea", "breathless", "chest pain",
    "चक्कर", "सिर दर्द", "सिरदर्द", "सर दर्द", "सरदर्द", "उल्टी", "सांस", "साँस", "सीने", "सीना",
    "गिर", "गिरा", "गिरी", "गिरना", "गिर गई", "गिर गया",
]
EXACT = {"so", "sans", "gir", "gira", "giri", "ulti", "coal", "सो", "गिर", "गिरा", "गिरी"}

SAFETY_ACTION_HI = (
    "कृपया सोने से पहले अंगीठी या हीटर बुझा दें या कमरे से बाहर रख दें, "
    "और खिड़की या दरवाज़ा थोड़ा खोल दें।"
)
SAFETY_112_HI = "अगर चक्कर आए या सिर में दर्द हो, तो तुरंत खुली हवा में जाएँ और 112 पर कॉल करें।"

_ACTION_MARKERS = ["खिड़की", "दरवाज़ा", "दरवाजा", "बुझा", "बाहर", "khidki", "window", "bujha"]


def _norm(text):
    text = unicodedata.normalize("NFC", (text or "")).lower()
    # keep letters, digits, Devanagari block (incl. matras); everything else -> space
    text = re.sub(r"[^\wऀ-ॿ]+", " ", text)
    return " " + re.sub(r"\s+", " ", text).strip() + " "


def _has_any(padded, terms):
    for t in terms:
        t = unicodedata.normalize("NFC", t).lower()
        needle = " " + t
        if t in EXACT:
            if (needle + " ") in padded:
                return True
        elif needle in padded:
            return True
    return False


def has_combustion_and_closed(text):
    p = _norm(text)
    return _has_any(p, COMBUSTION) and _has_any(p, CLOSED)


def has_symptoms(text):
    return _has_any(_norm(text), SYMPTOMS)


def max_risk(a, b):
    a = a if a in LEVELS else "amber"
    b = b if b in LEVELS else "amber"
    return a if LEVELS.index(a) >= LEVELS.index(b) else b


def apply_floor(transcript, risk, signals=None):
    """Return (risk, signals) with the floor applied. Never lowers `risk`."""
    signals = list(signals or [])
    out = risk if risk in LEVELS else "amber"
    if has_combustion_and_closed(transcript):
        out = max_risk(out, "red")
        if "closed_room_combustion" not in signals:
            signals.append("closed_room_combustion")
    if has_symptoms(transcript):
        out = max_risk(out, "red")
        if "co_symptoms" not in signals:
            signals.append("co_symptoms")
    return out, signals


def ensure_safety_reply(risk, reply_hi, transcript, signals=None):
    """PRD F5: a red reply always carries the safety action, and '112' if symptoms
    were mentioned. Appends a fixed Hindi line when the model's reply lacks it."""
    reply = (reply_hi or "").strip()
    if risk != "red":
        return reply
    if not any(m in reply.lower() for m in _ACTION_MARKERS):
        reply = (SAFETY_ACTION_HI + " " + reply).strip()  # action goes first
    symptoms = has_symptoms(transcript) or "co_symptoms" in (signals or [])
    if symptoms and "112" not in reply:
        reply = (reply + " " + SAFETY_112_HI).strip()
    return reply
