"""Fictional host, addresses and orders for the demo. Names, people and orders are fictional; map
pins sit on real streets around a Mumbai suburban station so the map looks right.

Order GK-1042 -> address A (railway detour). Starts EMPTY so the judge records it.
Order GK-2077 -> address B (different area, two shops both called "Apollo Medical",
                 a blocked lane with a customer-confirmed alternate). Pre-published.

RAILWAY_ROUTE is what a correct extraction of the demo script looks like. Tests
use it so they don't depend on the language model.
"""
import copy
import secrets

HOST = {"name": "Beige", "note": "Fictional food-delivery host app"}

DEMO_SCRIPT = ("Station ke East Gate pe ho toh Station Road flyover se west side aao. West Gate ke bahar Amul hai. "
               "Amul ki taraf muh karke khade ho, toh left wali gali mein teesra ghar mera hai.")


def _t(hi_latn, hi, mr, en):
    return {"hi_latn": hi_latn, "hi": hi, "mr": mr, "en": en}


RAILWAY_ROUTE = {
    "landmarks": [
        {"id": "l1", "name": "East Gate", "aliases": ["ईस्ट गेट", "East Gate station", "purv gate", "पूर्व गेट"],
         "feature": "", "side": "east", "lat": 19.16539, "lng": 72.85007, "pin_source": "seed"},
        {"id": "l2", "name": "West Gate", "aliases": ["वेस्ट गेट", "paschim gate", "पश्चिम गेट"], "feature": "", "side": "west",
         "lat": 19.16553, "lng": 72.84908, "pin_source": "seed"},
        {"id": "l3", "name": "Amul", "aliases": ["अमूल", "अमुल", "Amul shop", "Amul ki dukaan", "Amul dukaan"],
         "feature": "West Gate ke bahar", "side": "west", "lat": 19.16513, "lng": 72.84887, "pin_source": "seed"},
    ],
    "segments": [
        {"id": "s1", "from": "l1", "to": "l2", "via": "Station Road flyover", "via_point": [19.16558, 72.84957],
         "facing": None,
         "text": _t("Station Road flyover se west side aao.",
                    "Station Road flyover से west side आओ।",
                    "Station Road flyover वरून west बाजूला या.",
                    "Take the Station Road flyover to the west side."),
         "source": "Station ke East Gate pe ho toh Station Road flyover se west side aao.",
         "alternate_for": None, "confirmed": True},
        {"id": "s2", "from": "l2", "to": "l3", "via": "",
         "facing": None,
         "text": _t("West Gate ke bahar Amul hai.", "West Gate के बाहर Amul है।",
                    "West Gate च्या बाहेर Amul आहे.", "Amul is just outside West Gate."),
         "source": "West Gate ke bahar Amul hai.", "alternate_for": None, "confirmed": True},
        {"id": "s3", "from": "l3", "to": "home", "via": "",
         "facing": _t("Amul ki taraf muh karke khade ho.", "Amul की तरफ़ मुँह करके खड़े हो।",
                      "Amul कडे तोंड करून उभे राहा.", "Stand facing Amul."),
         "text": _t("Left wali gali mein teesra ghar mera hai.", "Left वाली गली में तीसरा घर मेरा है।",
                    "Left च्या गल्लीत तिसरे घर माझे आहे.", "My house is the third house in the lane on the left."),
         "source": "Amul ki taraf muh karke khade ho, toh left wali gali mein teesra ghar mera hai.",
         "alternate_for": None, "confirmed": True},
    ],
    "destination": {"hi_latn": "Left wali gali, teesra ghar", "hi": "Left वाली गली, तीसरा घर", "lat": 19.16499, "lng": 72.84856},
    "gaps": [],
}

# Address B: different names, a duplicate "Apollo Medical", and a blocked-lane alternate.
SECOND_ROUTE = {
    "landmarks": [
        {"id": "l1", "name": "Kalyani Pada Bus Depot", "aliases": ["Bus Depot", "बस डिपो", "depot", "डेपो"], "feature": "", "side": "",
         "lat": 19.18761, "lng": 72.84654, "pin_source": "seed"},
        {"id": "l2", "name": "Apollo Medical", "aliases": ["अपोलो मेडिकल", "Apollo"], "feature": "Bus Depot ke saamne wala", "side": "",
         "lat": 19.18745, "lng": 72.84680, "pin_source": "seed"},
        {"id": "l3", "name": "Shiv Mandir", "aliases": ["शिव मंदिर", "मंदिर", "mandir", "temple"], "feature": "", "side": "",
         "lat": 19.18644, "lng": 72.84600, "pin_source": "seed"},
        {"id": "l4", "name": "Apollo Medical", "aliases": ["अपोलो मेडिकल", "Apollo"], "feature": "School ke bagal wala", "side": "",
         "lat": 19.18547, "lng": 72.84548, "pin_source": "seed"},
    ],
    "segments": [
        {"id": "s1", "from": "l1", "to": "l3", "via": "Market gali", "via_point": [19.18742, 72.84610],
         "facing": None,
         "text": _t("Bus Depot se Market gali mein ghuso, pehla right lo, Shiv Mandir dikhega.",
                    "Bus Depot से Market गली में घुसो, पहला right लो, Shiv Mandir दिखेगा।",
                    "Bus Depot पासून Market गल्लीत शिरा, पहिला right घ्या, Shiv Mandir दिसेल.",
                    "From the Bus Depot go into Market lane, take the first right, and you'll see Shiv Mandir."),
         "source": "Bus Depot se Market gali mein ghuso, pehla right lo, Shiv Mandir dikhega. Raat 11 baje se subah 6 baje tak Market gali band rehti hai.",
         # B4: the market's shutters close the lane at night; riders then get s5.
         "closed": {"from": "23:00", "to": "06:00"},
         "alternate_for": None, "confirmed": True},
        {"id": "s5", "from": "l1", "to": "l3", "via": "Depot ke peeche wali service road", "via_point": [19.18696, 72.84637],
         "facing": None,
         "text": _t("Market gali band ho toh Depot ke peeche wali service road se seedha aao, Shiv Mandir left mein aayega.",
                    "Market गली बंद हो तो Depot के पीछे वाली service road से सीधा आओ, Shiv Mandir left में आएगा।",
                    "Market गल्ली बंद असेल तर Depot च्या मागच्या service road ने सरळ या, Shiv Mandir left ला येईल.",
                    "If Market lane is closed, come straight along the service road behind the Depot; Shiv Mandir will be on your left."),
         "source": "Market gali band ho toh Depot ke peeche wali service road se seedha aao, Shiv Mandir left mein aayega.",
         "alternate_for": "s1", "confirmed": True},
        {"id": "s2", "from": "l2", "to": "l3", "via": "",
         "facing": None,
         "text": _t("Apollo Medical se road cross mat karo, isi side pe aage chalo, Shiv Mandir aayega.",
                    "Apollo Medical से road cross मत करो, इसी side पे आगे चलो, Shiv Mandir आएगा।",
                    "Apollo Medical पासून रस्ता ओलांडू नका, याच बाजूने पुढे चला, Shiv Mandir येईल.",
                    "From Apollo Medical don't cross the road, keep walking on this side, and you'll reach Shiv Mandir."),
         "source": "Apollo Medical se road cross mat karo, isi side pe aage chalo, Shiv Mandir aayega.",
         "alternate_for": None, "confirmed": True},
        {"id": "s3", "from": "l3", "to": "home", "via": "",
         "facing": _t("Mandir ki taraf peeth karke khade ho.", "Mandir की तरफ़ पीठ करके खड़े हो।",
                      "मंदिराकडे पाठ करून उभे राहा.", "Stand with your back to the temple."),
         "text": _t("Saamne wali peeli building Shanti Niwas hai, doosri manzil, room 12. Gate pe watchman ko Shanti Niwas bolo, seedhi chadh ke doosri manzil pe left mat mudna, seedha aakhri darwaza.",
                    "सामने वाली पीली building Shanti Niwas है, दूसरी मंज़िल, room 12। Gate पे watchman को Shanti Niwas बोलो, सीढ़ी चढ़ के दूसरी मंज़िल पे left मत मुड़ना, सीधा आख़िरी दरवाज़ा।",
                    "समोरची पिवळी building Shanti Niwas आहे, दुसरा मजला, room 12. Gate वर watchman ला Shanti Niwas सांगा, जिना चढून दुसऱ्या मजल्यावर left ला वळू नका, सरळ शेवटच्या दरवाज्यापर्यंत जा.",
                    "The yellow building in front is Shanti Niwas, second floor, room 12. Tell the watchman at the Gate \"Shanti Niwas\", climb to the second floor, don't turn left, go straight to the last door."),
         "source": "Mandir ki taraf peeth karke khade ho, saamne wali peeli building Shanti Niwas hai, doosri manzil, room 12. Gate pe watchman ko Shanti Niwas bolo, seedhi chadh ke doosri manzil pe left mat mudna, seedha aakhri darwaza.",
         "alternate_for": None, "confirmed": True},
        {"id": "s4", "from": "l4", "to": "l3", "via": "",
         "facing": None,
         "text": _t("School wale Apollo Medical se ulta mud ke 50 kadam, Shiv Mandir.",
                    "School वाले Apollo Medical से उल्टा मुड़ के 50 कदम, Shiv Mandir।",
                    "School जवळच्या Apollo Medical पासून मागे वळून 50 पावलं, Shiv Mandir.",
                    "From the Apollo Medical by the school, turn back and walk 50 steps to Shiv Mandir."),
         "source": "School wale Apollo Medical se ulta mud ke 50 kadam, Shiv Mandir.",
         "alternate_for": None, "confirmed": True},
    ],
    "destination": {"hi_latn": "Shanti Niwas, doosri manzil, room 12", "hi": "Shanti Niwas, दूसरी मंज़िल, room 12",
                    "lat": 19.18615, "lng": 72.84572},
    "gaps": [],
}

ADDRESSES = {
    "addr-a": {"label": "Home", "customer_name": "Meera Kulkarni",
               "address_text": "Flat 3, Gulmohar Chawl, Lane 2, Saraswati Nagar (West)",
               "station": "Saraswati Nagar", "demo_script": DEMO_SCRIPT, "seed_route": None,
               # The delivery pin (context only; never used to decide which side the rider is on).
               "pin": [19.16499, 72.84856],
               # Demo-only map suggestions so a judge doesn't have to place pins: names the
               # sample script uses -> real spots around the station. Shown as "suggested".
               "places": {"east gate": [19.16539, 72.85007], "west gate": [19.16553, 72.84908], "amul": [19.16513, 72.84887]},
               "via_places": {"flyover": [19.16558, 72.84957]}},
    "addr-b": {"label": "Farhan's home", "customer_name": "Farhan Shaikh",
               "address_text": "Room 12, Shanti Niwas, behind Shiv Mandir, Kalyani Pada",
               "station": "", "demo_script": "", "seed_route": SECOND_ROUTE, "pin": [19.18615, 72.84572],
               "places": {}, "via_places": {}},
}
ORDERS = {
    "GK-1042": {"address_id": "addr-a", "items": "2 × Veg Thali", "rider_name": "Ravi Pawar", "restaurant": "Saffron Table"},
    "GK-2077": {"address_id": "addr-b", "items": "1 × Masala Dosa", "rider_name": "Ravi Pawar", "restaurant": "Dakshin Tiffin House"},
}


def build_address(aid: str, now_iso: str, route: dict | None = None, doc_id: str | None = None,
                  sandbox: str = "", order_ids: list | None = None) -> dict:
    """aid = the demo address ("addr-a"); doc_id = this sandbox's copy of it."""
    a = ADDRESSES[aid]
    doc = {"id": doc_id or aid, "base": aid, "sandbox": sandbox, "order_ids": order_ids or [],
           "inbox": [], "photo_keys": [], "label": a["label"], "customer_name": a["customer_name"], "address_text": a["address_text"],
           "partner": HOST["name"], "demo": True, "demo_script": a["demo_script"],
           "pin": a.get("pin"), "places": a.get("places", {}), "via_places": a.get("via_places", {}),
           "owner_token": secrets.token_urlsafe(18), "rev": 0, "published": None, "draft": None,
           "history": [], "updated_at": now_iso}
    seed = route if route is not None else a["seed_route"]
    if seed:
        pub = copy.deepcopy(seed)
        pub.update({"rev": 1, "published_at": now_iso})
        doc["rev"], doc["published"] = 1, pub
        doc["history"].append({"rev": 1, "published_at": now_iso})
    return doc


def build_order(oid: str, now_iso: str, doc_id: str | None = None, address_id: str | None = None,
                sandbox: str = "") -> dict:
    o = ORDERS[oid]
    return {"id": doc_id or oid, "display_id": oid, "sandbox": sandbox,
            "address_id": address_id or o["address_id"], "items": o["items"], "rider_name": o["rider_name"],
            "restaurant": o.get("restaurant", ""), "total": None, "placed_at": None,
            "partner": HOST["name"], "rider_token": secrets.token_urlsafe(18), "session": None,
            "metrics": {"sessions": 0, "completed": 0, "handoffs": [], "turns": 0, "interruptions": 0,
                        "guidance_ms": []},
            "created_at": now_iso}
