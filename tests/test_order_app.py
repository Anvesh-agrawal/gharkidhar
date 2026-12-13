"""The ordering site (Beige) and the delivery partner app: placing an order, the rider
marking it delivered, and saved directions carrying over to the next order.
Offline: no API keys are used (see tests/test_gk_api.py)."""
from fastapi.testclient import TestClient

from app import main
from tests.test_gk_api import Rider, c, demo, owner, publish_railway, rider  # noqa: F401  (c is a fixture)


def place(c, display_id="GK-1042", **kw):
    body = {"restaurant": "Saffron Table", "items": "2 × Veg Thali, 1 × Sweet Lassi", "total": 486, **kw}
    return c.post(f"/api/gk/demo/orders/{display_id}/place", json=body)


def orders(resp):
    return {o["display_id"]: o for o in resp.json()["orders"]}


def test_pages_are_the_ordering_site_and_the_partner_app(c):
    home, partner, host = c.get("/"), c.get("/partner"), c.get("/host")
    assert home.status_code == partner.status_code == host.status_code == 200
    assert "Beige · Food delivery" in home.text and "Beige Partner" in partner.text
    for page in (home.text, partner.text):                 # judges never see the word
        assert "demo" not in page.lower().replace("/api/gk/demo", "")


def test_placing_an_order_records_what_was_ordered(c):
    demo(c)
    r = place(c)
    assert r.status_code == 200, r.text
    o = orders(r)["GK-1042"]
    assert (o["restaurant"], o["items"], o["total"], o["status"]) == ("Saffron Table", "2 × Veg Thali, 1 × Sweet Lassi", 486, "active")
    assert o["placed_at"] and o["rider_name"] == "Ravi Pawar"
    view = c.get(f"/api/gk/orders/{o['order_id']}", headers=rider(o)).json()["order"]
    assert view["restaurant"] == "Saffron Table" and view["total"] == 486


def test_place_strips_markup_and_refuses_bad_totals(c):
    demo(c)
    o = orders(place(c, restaurant="<b>Saffron</b> Table", items="1 × <script>x</script>Dal"))["GK-1042"]
    assert "<" not in o["restaurant"] and "<" not in o["items"]
    assert place(c, total=-5).status_code == 422
    assert place(c, total=10**9).status_code == 422
    assert place(c, items="x" * 500).status_code == 422


def test_place_is_only_for_my_own_orders_and_my_own_site(c):
    demo(c)
    assert place(c, "GK-9999").status_code == 404
    assert c.post("/api/gk/demo/orders/GK-1042/place", json={"restaurant": "A", "items": "B", "total": 1},
                  headers={"origin": "https://evil.example"}).status_code == 403
    with TestClient(main.app) as c2:                       # no visitor cookie
        assert place(c2).status_code == 404


def test_rider_marks_delivered_and_loses_the_directions(c):
    o = demo(c)["GK-2077"]
    assert Rider(c, o).say("Bus Depot pe hoon")["segment_id"] == "s1"
    oid = o["order_id"]
    assert c.post(f"/api/gk/orders/{oid}/delivered", headers={"x-rider-token": "wrong"}).status_code in (401, 403)
    assert c.post(f"/api/gk/orders/{oid}/delivered", headers=rider(o)).status_code == 200
    assert c.get(f"/api/gk/orders/{oid}", headers=rider(o)).status_code == 410
    assert c.get(f"/api/gk/orders/{oid}/pack", headers=rider(o)).status_code == 410
    assert orders(c.get("/api/gk/demo"))["GK-2077"]["status"] == "delivered"


def test_saved_directions_carry_over_to_the_next_order(c):
    o = demo(c)["GK-1042"]
    publish_railway(c, o)
    first = orders(place(c))["GK-1042"]
    assert first["has_route"]
    assert c.post(f"/api/gk/orders/{first['order_id']}/delivered", headers=rider(first)).status_code == 200
    again = orders(place(c, restaurant="Dakshin Tiffin House", items="1 × Masala Dosa", total=130))["GK-1042"]
    assert again["status"] == "active" and again["has_route"] and again["restaurant"] == "Dakshin Tiffin House"
    assert again["rider_token"] != first["rider_token"]                     # the last trip's link is dead
    assert c.get(f"/api/gk/orders/{again['order_id']}", headers=rider(first)).status_code == 410
    assert Rider(c, again).say("Amul ke saamne hoon")["segment_id"]          # the new rider gets the saved way


def test_qr_opens_the_partner_app(c):
    demo(c)
    r = c.get("/api/gk/demo/qr?order=GK-2077")
    assert r.status_code == 200 and b"<svg" in r.content


def test_a_reorder_always_gets_a_fresh_rider_link(c):
    """The last rider may have only opened the order (no question asked): their link must
    still stop working when the customer orders again (review, 13 Dec)."""
    demo(c)
    first = orders(place(c))["GK-1042"]
    assert c.get(f"/api/gk/orders/{first['order_id']}", headers=rider(first)).status_code == 200
    again = orders(place(c, items="1 × Dal Makhani", total=200))["GK-1042"]
    assert again["rider_token"] != first["rider_token"]
    assert c.get(f"/api/gk/orders/{again['order_id']}", headers=rider(first)).status_code == 410
    assert c.get(f"/api/gk/orders/{again['order_id']}/pack", headers=rider(first)).status_code == 410
    assert c.get(f"/api/gk/orders/{again['order_id']}", headers=rider(again)).status_code == 200


def test_marking_delivered_twice_says_already_closed(c):
    o = demo(c)["GK-2077"]
    assert c.post(f"/api/gk/orders/{o['order_id']}/delivered", headers=rider(o)).status_code == 200
    assert c.post(f"/api/gk/orders/{o['order_id']}/delivered", headers=rider(o)).status_code == 410   # the app shows "Delivered"


def test_no_key_names_reach_the_customers_screen(c, monkeypatch):
    from app import ai, config, drafting
    async def off(*a, **k): raise ai.AIError("GROQ_API_KEY is not set")
    monkeypatch.setattr(config, "GROQ_API_KEY", "")
    monkeypatch.setattr(drafting, "extract", off)
    o = demo(c)["GK-1042"]
    r = c.post(f"/api/gk/addresses/{o['address_id']}/draft", json={"text": "East Gate se flyover lo, Amul ke paas left"}, headers=owner(o))
    assert r.status_code == 200 and r.json()["manual"] is True
    assert "API_KEY" not in r.json()["error"] and "GROQ" not in r.json()["error"].upper()
    page = c.get("/embed/customer").text
    assert "API_KEY is not set" not in page


def test_older_visitor_copies_get_the_proper_names(c):
    """A visitor from before the ordering site has "Meera" / "Rider" stored: they are
    upgraded once, and their saved directions are kept."""
    import asyncio
    from app import gk_api
    o = demo(c)["GK-1042"]
    publish_railway(c, o)
    async def age():
        od = await gk_api.get_doc(f"gk/orders/{o['order_id']}"); ad = await gk_api.get_doc(f"gk/addresses/{o['address_id']}")
        od["rider_name"] = "Rider"; od.pop("restaurant", None); ad["customer_name"], ad["label"] = "Meera", "Home"
        await gk_api.save_doc(f"gk/orders/{o['order_id']}", od); await gk_api.save_doc(f"gk/addresses/{o['address_id']}", ad)
    asyncio.run(age())
    now = orders(c.get("/api/gk/demo"))["GK-1042"]
    assert (now["customer_name"], now["rider_name"], now["restaurant"]) == ("Meera Kulkarni", "Ravi Pawar", "Saffron Table")
    assert now["has_route"] and now["owner_token"] == o["owner_token"]
