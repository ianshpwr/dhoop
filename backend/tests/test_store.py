import pytest

from lib import store


def exercise():
    store.put_family("sharma", {"name": "Sharma", "email": "a@b.c", "elderIds": ["nani", "dadaji"]})
    store.put_elder("nani", {"name": "Nani", "city": "Lucknow", "lat": 26.85, "lon": 80.95,
                             "familyId": "sharma", "thresholdC": 8})
    store.put_elder("dadaji", {"name": "Dadaji", "city": "Amritsar", "lat": 31.63, "lon": 74.87,
                               "familyId": "sharma", "thresholdC": 8})
    assert store.get_family("sharma")["elderIds"] == ["nani", "dadaji"]
    e = store.get_elder("nani")
    assert e["city"] == "Lucknow" and e["lat"] == 26.85 and e["thresholdC"] == 8
    assert "PK" not in e and "SK" not in e
    assert store.get_elder("ghost") is None
    assert [x["id"] for x in store.list_elders_of_family("sharma")] == ["nani", "dadaji"]
    assert store.list_elders_of_family("nobody") == []
    assert sorted(x["id"] for x in store.list_all_elders()) == ["dadaji", "nani"]

    assert store.latest_checkin("nani") is None
    assert store.latest_coldnight("nani") is None
    store.put_coldnight("nani", "2026-12-19", 5.5, "t1")
    store.put_coldnight("nani", "2026-12-20", 4, "t2")
    assert store.get_coldnight("nani", "2026-12-20")["minTempC"] == 4
    assert store.latest_coldnight("nani")["date"] == "2026-12-20"
    assert store.get_coldnight("nani", "2026-01-01") is None

    store.add_checkin("nani", "2026-12-20T21:00:00+05:30", {"kind": "night", "risk": "amber", "signals": ["a"]})
    store.add_checkin("nani", "2026-12-21T07:00:00+05:30", {"kind": "morning", "risk": "green", "signals": []})
    last = store.latest_checkin("nani")
    assert last["kind"] == "morning" and last["at"].startswith("2026-12-21")
    assert len(store.list_checkins("nani")) == 2
    assert store.latest_checkin("dadaji") is None


def test_local_file_store(tmp_path):
    exercise()
    # persisted to disk: a fresh read sees it
    assert store.get_family("sharma") is not None


def test_local_memory_store(monkeypatch):
    monkeypatch.setenv("DHOOP_LOCAL_STORE", ":memory:")
    store._mem.clear()
    exercise()
    store._mem.clear()


def test_dynamodb_backend_with_moto(monkeypatch):
    moto = pytest.importorskip("moto")
    import boto3
    monkeypatch.delenv("DHOOP_LOCAL", raising=False)
    for k in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"):
        monkeypatch.setenv(k, "x")
    monkeypatch.setenv("AWS_REGION", "us-east-1")
    monkeypatch.setenv("TABLE_NAME", "dhoop")
    with moto.mock_aws():
        boto3.client("dynamodb", region_name="us-east-1").create_table(
            TableName="dhoop", BillingMode="PAY_PER_REQUEST",
            AttributeDefinitions=[{"AttributeName": "PK", "AttributeType": "S"},
                                  {"AttributeName": "SK", "AttributeType": "S"}],
            KeySchema=[{"AttributeName": "PK", "KeyType": "HASH"}, {"AttributeName": "SK", "KeyType": "RANGE"}])
        exercise()
