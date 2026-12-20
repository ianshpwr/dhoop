import pytest

from lib import risk


@pytest.mark.parametrize("text", [
    "Haan beta, angithi jala ke so rahi hoon, khidki band hai",
    "मैं अंगीठी जलाकर सो रही हूँ, खिड़की बंद है",
    "HEATER on, room closed",
    "sigri raat bhar jalti hai",
    "कोयला जल रहा है और दरवाज़ा बंद है",
    "blower chalakar sota hoon",
])
def test_combustion_closed_is_red(text):
    r, s = risk.apply_floor(text, "green")
    assert r == "red" and "closed_room_combustion" in s


@pytest.mark.parametrize("text", [
    "mujhe chakkar aa raha hai",
    "सिर दर्द हो रहा है",
    "SAANS phool rahi hai",
    "seene mein dard",
    "उल्टी जैसा लग रहा है",
    "I feel dizzy and have a headache",
])
def test_symptoms_red(text):
    r, s = risk.apply_floor(text, "green")
    assert r == "red" and "co_symptoms" in s and "fall_or_injury" not in s


@pytest.mark.parametrize("text", ["मैं गिर गई थी", "gir gayi aaj subah", "gir gaya tha", "I fell in the bathroom"])
def test_fall_is_fall_not_co(text):
    r, s = risk.apply_floor(text, "green")
    assert r == "red" and s == ["fall_or_injury"]
    reply = risk.ensure_safety_reply(r, "आप ठीक रहें।", text, s)
    assert "112" in reply and "अंगीठी" not in reply


@pytest.mark.parametrize("text", [
    "angithi jala ke soyi hoon",
    "angithi jala ke soi hoon",
    "angithi jalakar sona hai",
    "heater chalakar sojati hoon",
    "angithi jala ke sojaungi",
    "sigri jala ke so jaungi",
    "brazier lekar leti hoon",
    "angithi ke paas soke uthungi",
    "अंगीठी जलाकर सोयी हूँ",
    "अंगीठी जलाकर सोई हूँ",
    "अंगीठी जलाकर सोना है",
    "अंगीठी जलाकर सोकर उठी",
    "हीटर चलाकर लेटी हूँ",
    "अंगीठी जलाकर सो रही हूँ",
    "अंगीठी जलाकर सो जाऊंगी",
])
def test_sleep_forms_with_combustion_red(text):
    r, s = risk.apply_floor(text, "green")
    assert r == "red" and "closed_room_combustion" in s, text


@pytest.mark.parametrize("text", ["heater is nice, girl and sofa", "soil hai, sona mehnga hai", "coal ka daam"])
def test_sleep_forms_no_substring_match(text):
    # "sona" alone (gold) without a combustion word, "soil"/"sofa"/"girl" never trigger
    assert risk.apply_floor(text, "green")[0] == "green"


def test_ventilation_open_detection():
    assert risk.ventilation_open("angithi jali hai, khidki khuli hai")
    assert risk.ventilation_open("heater on, window open")
    assert not risk.ventilation_open("khidki khuli hai par darwaza band hai")
    assert not risk.ventilation_open("khidki band hai")


@pytest.mark.parametrize("text", [
    "Mujhe thand lag rahi hai, do kambal hain",
    "I am a girl and the sofa is nice",
    "also so cold today",
    "ठीक हूँ, खाना खा लिया",
    "",
    None,
])
def test_benign_not_raised(text):
    r, s = risk.apply_floor(text, "green")
    assert r == "green" and s == []


def test_heater_alone_not_floor_red():
    # combustion without any closed-room word does not trigger the floor
    r, _ = risk.apply_floor("heater hai bas", "amber")
    assert r == "amber"


def test_never_lowers():
    assert risk.apply_floor("sab theek hai", "red")[0] == "red"
    assert risk.apply_floor("sab theek hai", "amber")[0] == "amber"
    assert risk.apply_floor("sab theek hai", "bogus")[0] == "amber"


def test_signals_not_duplicated():
    r, s = risk.apply_floor("angithi band kamra", "red", ["closed_room_combustion"])
    assert s.count("closed_room_combustion") == 1


def test_safety_reply_appends_action_and_112():
    t = "angithi jala ke so rahi hoon, chakkar aa raha hai"
    out = risk.ensure_safety_reply("red", "आप ठीक रहें।", t, ["co_symptoms"])
    assert out.startswith(risk.SAFETY_ACTION_HI)
    assert "112" in out


def test_safety_reply_leaves_good_reply():
    good = "अंगीठी बुझा दीजिए और खिड़की खोलिए। चक्कर आए तो 112 पर कॉल करें।"
    assert risk.ensure_safety_reply("red", good, "chakkar", ["co_symptoms"]) == good


def test_safety_reply_no_112_without_symptoms_and_not_red():
    out = risk.ensure_safety_reply("red", "ठीक", "angithi band", ["closed_room_combustion"])
    assert "112" not in out and risk.SAFETY_ACTION_HI in out
    assert risk.ensure_safety_reply("amber", "ठीक है", "chakkar", []) == "ठीक है"


@pytest.mark.parametrize("text", [
    "कमरे में धुआं है और घुटन हो रही है",
    "ghutan ho rahi hai",
    "mera dam ghut raha hai",
    "I feel suffocated",
    "wo behosh ho gayi",
    "वह बेहोश है",
    "they are unconscious",
])
def test_suffocation_unconscious_red_alone(text):
    r, s = risk.apply_floor(text, "green")
    assert r == "red" and "co_symptoms" in s


@pytest.mark.parametrize("text", [
    "कमरे में धुआं है, सो रही हूँ",
    "dhuan bhara hai aur darwaza band hai",
    "smoke in the room, window closed",
    "सिगरी जल रही है दरवाज़ा बंद",
    "सिगरी जल रही है दरवाज़ा बन्द",
    "chulha jalakar soyi hoon",
    "चूल्हा जला है, दरवाज़ा बंद",
    "alav jala ke so gaya",
    "अलाव जलाकर सो गए",
    "kangri lekar band kamre mein",
])
def test_new_combustion_and_closed_variants(text):
    r, s = risk.apply_floor(text, "green")
    assert r == "red" and "closed_room_combustion" in s, text


def test_smoke_alone_not_floor_red():
    assert risk.apply_floor("kitchen mein dhuan hai", "green")[0] == "green"


def test_reply_needs_real_action_not_generic_words():
    generic = "बाहर बहुत ठंड है, गरम रहिए। खिड़की बंद रखिए।"
    out = risk.ensure_safety_reply("red", generic, "angithi band", ["closed_room_combustion"])
    assert out.startswith(risk.SAFETY_ACTION_HI)
    only_verb = "खिड़की खोल दीजिए।"  # no heat source named -> not enough
    assert risk.ensure_safety_reply("red", only_verb, "angithi band", [])\
        .startswith(risk.SAFETY_ACTION_HI)
    ok = "अंगीठी बुझाकर बाहर रख दीजिए और खिड़की खोलिए।"
    assert risk.ensure_safety_reply("red", ok, "angithi band", []) == ok


def test_fixed_action_line_passes_its_own_check():
    assert risk._reply_has_action(risk.SAFETY_ACTION_HI)


def test_model_fall_signal_adds_112_even_if_floor_misses():
    out = risk.ensure_safety_reply("red", "आराम कीजिए।", "mujhe takleef hai", ["fall_or_injury"])
    assert "112" in out
