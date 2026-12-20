import os

import yaml

PATH = os.path.join(os.path.dirname(__file__), "..", "template.yaml")


def load():
    class L(yaml.SafeLoader):
        pass

    def multi(loader, suffix, node):
        if isinstance(node, yaml.ScalarNode):
            return {suffix: loader.construct_scalar(node)}
        if isinstance(node, yaml.SequenceNode):
            return {suffix: loader.construct_sequence(node)}
        return {suffix: loader.construct_mapping(node)}

    L.add_multi_constructor("!", multi)
    with open(PATH) as f:
        return yaml.load(f, L)


def test_template_structure():
    t = load()
    r = t["Resources"]
    assert t["Globals"]["Function"]["Timeout"] == 90 and t["Globals"]["Function"]["Runtime"] == "python3.12"
    url = r["ApiFn"]["Properties"]["FunctionUrlConfig"]
    assert url["AuthType"] == "NONE" and url["Cors"]["AllowOrigins"] == ["*"]
    for fn, cron in (("ColdNightFn", "cron(0 19 * * ? *)"), ("MissedFn", "cron(0 10 * * ? *)")):
        ev = list(r[fn]["Properties"]["Events"].values())[0]
        assert ev["Type"] == "ScheduleV2" and ev["Properties"]["ScheduleExpression"] == cron
        assert ev["Properties"]["ScheduleExpressionTimezone"] == "Asia/Kolkata"
    assert r["Table"]["Properties"]["BillingMode"] == "PAY_PER_REQUEST"
    p = t["Parameters"]
    assert p["OpenRouterApiKey"]["NoEcho"] is True and p["AlertEmail"]["Default"] == "monkeydturture@gmail.com"
    actions = {a for s in r["ApiFn"]["Properties"]["Policies"][0]["Statement"]
               for a in ([s["Action"]] if isinstance(s["Action"], str) else s["Action"])}
    assert "bedrock:InvokeModel" not in actions and not any(a.startswith("bedrock") for a in actions)
    assert {"transcribe:StartTranscriptionJob", "transcribe:GetTranscriptionJob", "polly:SynthesizeSpeech",
            "sns:Publish", "dynamodb:PutItem", "s3:PutObject"} <= actions
    assert r["Bucket"]["Properties"]["CorsConfiguration"]["CorsRules"][0]["AllowedMethods"] == ["PUT"]


def test_no_cors_in_code():
    src = os.path.join(os.path.dirname(__file__), "..", "src")
    for name in ("api.py", "jobs.py"):
        text = open(os.path.join(src, name)).read().lower()
        assert "access-control" not in text
