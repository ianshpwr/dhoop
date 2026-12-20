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
    "मैं गिर गई थी",
    "gir gayi aaj subah",
    "उल्टी जैसा लग रहा है",
])
def test_symptoms_red(text):
    r, s = risk.apply_floor(text, "green")
    assert r == "red" and "co_symptoms" in s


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
