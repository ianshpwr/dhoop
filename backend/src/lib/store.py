"""Single-table storage (PRD section 12). Same interface for DynamoDB and local mode.

Items (PK / SK):
  FAMILY#<id>  PROFILE            name, email, elderIds[]
  ELDER#<id>   PROFILE            name, relation, city, lat, lon, phone, familyId, thresholdC
  ELDER#<id>   COLDNIGHT#<date>   minTempC, createdAt
  ELDER#<id>   CHECKIN#<ISO>      kind, transcript, risk, signals[], reasonEn, replyHi, tempC, at

Local mode (DHOOP_LOCAL=1): a JSON file (DHOOP_LOCAL_STORE, default
backend/.local_store/store.json) or in-memory when DHOOP_LOCAL_STORE=":memory:".
Public functions return plain dicts without PK/SK.
"""
import json
import os
import threading
from decimal import Decimal

_lock = threading.Lock()
_mem = {}


def is_local():
    return os.environ.get("DHOOP_LOCAL") == "1"


def _clean(item):
    if item is None:
        return None
    return {k: v for k, v in _unwrap(item).items() if k not in ("PK", "SK")}


def _unwrap(v):
    if isinstance(v, Decimal):
        return int(v) if v == v.to_integral_value() else float(v)
    if isinstance(v, dict):
        return {k: _unwrap(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_unwrap(x) for x in v]
    return v


def _wrap(v):
    """Floats -> Decimal for DynamoDB; drop None (DynamoDB rejects empty values less nicely)."""
    if isinstance(v, float):
        return Decimal(str(v))
    if isinstance(v, dict):
        return {k: _wrap(x) for k, x in v.items() if x is not None}
    if isinstance(v, list):
        return [_wrap(x) for x in v]
    return v


# ------------------------------------------------------------- raw backends
def _local_path():
    p = os.environ.get("DHOOP_LOCAL_STORE")
    if p:
        return p
    return os.path.join(os.path.dirname(__file__), "..", "..", ".local_store", "store.json")


def _local_load():
    p = _local_path()
    if p == ":memory:":
        return _mem
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, ValueError):
        return {}


def _local_save(data):
    p = _local_path()
    if p == ":memory:":
        return
    os.makedirs(os.path.dirname(os.path.abspath(p)), exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, p)


def _table():
    import boto3  # imported lazily so local mode needs no AWS config
    return boto3.resource("dynamodb", region_name=os.environ.get("AWS_REGION", "us-east-1")).Table(
        os.environ.get("TABLE_NAME", "dhoop"))


def _put(pk, sk, attrs):
    item = dict(attrs, PK=pk, SK=sk)
    if is_local():
        with _lock:
            data = _local_load()
            data[pk + "|" + sk] = json.loads(json.dumps(item))
            _local_save(data)
    else:
        _table().put_item(Item=_wrap(item))


def _get(pk, sk):
    if is_local():
        with _lock:
            return _clean(_local_load().get(pk + "|" + sk))
    return _clean(_table().get_item(Key={"PK": pk, "SK": sk}).get("Item"))


def _query(pk, sk_prefix, newest_first=False, limit=None):
    """Items with PK and SK beginning with sk_prefix, sorted by SK."""
    if is_local():
        with _lock:
            data = _local_load()
        rows = [v for v in data.values() if v["PK"] == pk and v["SK"].startswith(sk_prefix)]
        rows.sort(key=lambda r: r["SK"], reverse=newest_first)
        rows = rows[:limit] if limit else rows
        return [_clean(r) for r in rows]
    from boto3.dynamodb.conditions import Key
    kw = {"KeyConditionExpression": Key("PK").eq(pk) & Key("SK").begins_with(sk_prefix),
          "ScanIndexForward": not newest_first}
    if limit:
        kw["Limit"] = limit
    return [_clean(i) for i in _table().query(**kw).get("Items", [])]


def _scan_profiles(pk_prefix):
    if is_local():
        with _lock:
            data = _local_load()
        return [_clean(v) for v in data.values()
                if v["PK"].startswith(pk_prefix) and v["SK"] == "PROFILE"]
    from boto3.dynamodb.conditions import Attr
    items, kw = [], {"FilterExpression": Attr("SK").eq("PROFILE") & Attr("PK").begins_with(pk_prefix)}
    t = _table()
    while True:
        r = t.scan(**kw)
        items += r.get("Items", [])
        if "LastEvaluatedKey" not in r:
            break
        kw["ExclusiveStartKey"] = r["LastEvaluatedKey"]
    return [_clean(i) for i in items]


# --------------------------------------------------------------- public API
def put_family(family_id, attrs):
    _put("FAMILY#" + family_id, "PROFILE", dict(attrs, id=family_id))


def get_family(family_id):
    return _get("FAMILY#" + family_id, "PROFILE")


def put_elder(elder_id, attrs):
    _put("ELDER#" + elder_id, "PROFILE", dict(attrs, id=elder_id))


def get_elder(elder_id):
    return _get("ELDER#" + elder_id, "PROFILE")


def list_all_elders():
    return _scan_profiles("ELDER#")


def list_elders_of_family(family_id):
    fam = get_family(family_id)
    if not fam:
        return []
    out = []
    for eid in fam.get("elderIds", []):
        e = get_elder(eid)
        if e:
            out.append(e)
    return out


def put_coldnight(elder_id, date, min_temp_c, created_at):
    _put("ELDER#" + elder_id, "COLDNIGHT#" + date,
         {"date": date, "minTempC": min_temp_c, "createdAt": created_at})


def get_coldnight(elder_id, date):
    return _get("ELDER#" + elder_id, "COLDNIGHT#" + date)


def latest_coldnight(elder_id):
    rows = _query("ELDER#" + elder_id, "COLDNIGHT#", newest_first=True, limit=1)
    return rows[0] if rows else None


def add_checkin(elder_id, at_iso, attrs):
    _put("ELDER#" + elder_id, "CHECKIN#" + at_iso, dict(attrs, at=at_iso))


def latest_checkin(elder_id):
    rows = _query("ELDER#" + elder_id, "CHECKIN#", newest_first=True, limit=1)
    return rows[0] if rows else None


def list_checkins(elder_id):
    return _query("ELDER#" + elder_id, "CHECKIN#")


def get_alert_marker(elder_id):
    """When the last RED alert was sent for this elder ({'at': iso}) or None."""
    return _get("ELDER#" + elder_id, "ALERT#RED")


def put_alert_marker(elder_id, at_iso):
    _put("ELDER#" + elder_id, "ALERT#RED", {"at": at_iso})
