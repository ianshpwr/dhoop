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
    "सिगरी", "chulha", "chulah", "चूल्हा", "चूल्हे", "alav", "अलाव", "kangri", "kangdi", "कांगड़ी", "कांगरी",
]
# smoke counts like a combustion source when the room is closed / the elder is asleep
SMOKE = ["dhuan", "dhuaan", "dhuwan", "dhunwa", "smoke", "धुआं", "धुआँ", "धुंआ", "धुँआ", "धुवां"]
CLOSED = [
    "band", "bandh", "closed", "khidki", "window", "raat bhar", "raatbhar", "night long",
    "overnight", "so", "sleep", "sota", "soya", "soye", "sote", "sone", "soti", "soun",
    "soyi", "soi", "sona", "soke", "sokar", "sojati", "sojata", "sojaungi", "sojaunga", "soungi",
    "so jaungi", "so jati", "so rahi", "leti", "lete", "let jaungi",
    "बंद", "बन्द", "बंध", "darwaza band", "दरवाज़ा बंद", "दरवाजा बंद", "दरवाज़ा बन्द",
    "खिड़की", "रात भर", "रातभर", "सो", "सोती", "सोता", "सोते", "सोने", "सोऊं", "सोऊँ",
    "सोई", "सोयी", "सोया", "सोना", "सोकर", "सो रही", "सो जाती", "सो जाऊंगी", "सो जाऊँगी",
    "सोऊंगी", "सोऊँगी", "लेटी", "लेटे", "लेटकर",
]
# True CO-poisoning / emergency symptoms -> signal co_symptoms
CO_SYMPTOMS = [
    "chakkar", "sir dard", "sar dard", "sirdard", "sardard", "ulti", "saans", "sans",
    "seene", "seena",
    "dizzy", "dizziness", "headache", "vomit", "nausea", "breathless", "chest pain",
    "ghutan", "dam ghut", "suffocat", "behosh", "unconscious",
    "चक्कर", "सिर दर्द", "सिरदर्द", "सर दर्द", "सरदर्द", "उल्टी", "सांस", "साँस", "सीने", "सीना",
    "घुटन", "दम घुट", "बेहोश",
]
# A fall -> signal fall_or_injury (still red, still gets the 112 line)
FALLS = [
    "gir", "gira", "giri", "girna", "girne", "girgayi", "girgaya", "girgai", "gir gayi", "gir gaya", "gir gai",
    "fell", "fallen", "fall down",
    "गिर", "गिरा", "गिरी", "गिरना", "गिरने", "गिर गई", "गिर गयी", "गिर गया",
]
EXACT = {"so", "sans", "gir", "gira", "giri", "ulti", "coal", "soi", "soyi", "sona", "sone", "soke",
         "sokar", "leti", "lete", "fell",
         "सो", "गिर", "गिरा", "गिरी", "सोई", "सोयी", "सोया", "सोना", "सोकर", "लेटी", "लेटे", "लेटकर"}
# window words that say the window/door is open (used only to word the reason)
OPEN_WORDS = ["khuli", "khula", "khule", "khuli hai", "open", "opened", "खुली", "खुला", "खुले"]
HARD_CLOSED = ["band", "bandh", "closed", "बंद", "बन्द"]

SAFETY_ACTION_HI = (
    "सोने से पहले अंगीठी या हीटर को बुझाकर कमरे से बाहर रख दें, "
    "और ताज़ी हवा के लिए खिड़की या दरवाज़ा ज़रा-सा खोले रखें।"
)
SAFETY_112_HI = "अगर चक्कर आए या सिर में दर्द हो, तो तुरंत खुली हवा में जाएँ और 112 पर कॉल करें।"

SAFETY_112_FALL_HI = "गिरने के बाद चोट, दर्द या चक्कर हो तो तुरंत 112 पर कॉल करें।"

# A reply "has the action" only with an action verb AND the heat source named together.
_ACTION_OBJECTS = ["अंगीठी", "हीटर", "सिगड़ी", "ब्लोअर", "angithi", "heater", "sigri", "blower"]
_ACTION_VERBS = ["बुझा", "बाहर रख", "खोल", "bujha", "bahar rakh", "khol"]


def _reply_has_action(reply):
    r = unicodedata.normalize("NFC", reply).lower()
    return any(o in r for o in _ACTION_OBJECTS) and any(v in r for v in _ACTION_VERBS)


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
    return (_has_any(p, COMBUSTION) or _has_any(p, SMOKE)) and _has_any(p, CLOSED)


def has_co_symptoms(text):
    return _has_any(_norm(text), CO_SYMPTOMS)


def has_fall(text):
    return _has_any(_norm(text), FALLS)


def has_symptoms(text):
    """Any emergency (CO symptom or fall): red, and the reply must carry 112."""
    return has_co_symptoms(text) or has_fall(text)


def ventilation_open(text):
    """Transcript says the window/door is open and never says it is closed."""
    p = _norm(text)
    return _has_any(p, OPEN_WORDS) and not _has_any(p, HARD_CLOSED)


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
    if has_co_symptoms(transcript):
        out = max_risk(out, "red")
        if "co_symptoms" not in signals:
            signals.append("co_symptoms")
    if has_fall(transcript):
        out = max_risk(out, "red")
        if "fall_or_injury" not in signals:
            signals.append("fall_or_injury")
    return out, signals


def ensure_safety_reply(risk, reply_hi, transcript, signals=None):
    """PRD F5: a red reply always carries the safety action, and '112' if symptoms
    were mentioned. Appends a fixed Hindi line when the model's reply lacks it."""
    reply = (reply_hi or "").strip()
    if risk != "red":
        return reply
    signals = signals or []
    co = has_co_symptoms(transcript) or "co_symptoms" in signals
    fall = has_fall(transcript) or "fall_or_injury" in signals
    combustion = "closed_room_combustion" in signals or has_combustion_and_closed(transcript)
    fall_only = fall and not co and not combustion
    if not fall_only and not _reply_has_action(reply):
        reply = (SAFETY_ACTION_HI + " " + reply).strip()  # action goes first
    if (co or fall) and "112" not in reply:
        reply = (reply + " " + (SAFETY_112_HI if co else SAFETY_112_FALL_HI)).strip()
    return reply
