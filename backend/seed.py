"""Seed the demo family (PRD section 12 + CLAUDE.md override 3).

  DHOOP_LOCAL=1 python backend/seed.py            # local JSON store
  TABLE_NAME=dhoop python backend/seed.py          # real DynamoDB (needs AWS creds)
  add --no-geocode to skip the Open-Meteo geocoding call
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "src"))

from lib import store, weather  # noqa: E402

FAMILY_ID = "sharma"
FAMILY_EMAIL = "monkeydturture@gmail.com"

# lat/lon fallbacks are used when geocoding is unreachable
ELDERS = [
    {"id": "nani", "name": "Nani", "relation": "grandmother", "city": "Lucknow",
     "lat": 26.8467, "lon": 80.9462, "phone": "+910000000001"},
    {"id": "dadaji", "name": "Dadaji", "relation": "grandfather", "city": "Amritsar",
     "lat": 31.6340, "lon": 74.8723, "phone": "+910000000002"},
]


def run(use_geocode=True):
    ids = []
    for e in ELDERS:
        e = dict(e)
        if use_geocode:
            pos = weather.geocode(e["city"])
            if pos:
                e["lat"], e["lon"] = pos
        eid = e.pop("id")
        store.put_elder(eid, dict(e, familyId=FAMILY_ID, thresholdC=8))
        ids.append(eid)
    store.put_family(FAMILY_ID, {"name": "Sharma family", "email": FAMILY_EMAIL, "elderIds": ids})
    return ids


if __name__ == "__main__":
    done = run(use_geocode="--no-geocode" not in sys.argv)
    print("seeded family '%s' with elders: %s (%s)" % (
        FAMILY_ID, ", ".join(done), "local store" if store.is_local() else "DynamoDB"))
