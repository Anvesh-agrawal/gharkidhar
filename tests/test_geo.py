"""Unit tests for 'where is the rider on the route' — no network needed."""
from app.geo import haversine_m, locate

# A small route heading roughly north-east, ~60-80 m between steps
STEPS = [
    {"lat": 19.07600, "lng": 72.87770},  # 1 Station Road / Maximal
    {"lat": 19.07650, "lng": 72.87810},  # 2 Navrang Hotel
    {"lat": 19.07670, "lng": 72.87840},  # 3 Amul, gate 2
    {"lat": 19.07690, "lng": 72.87860},  # 4 destination
]


def test_haversine_known_distance():
    # 0.001 deg latitude is ~111 m
    assert 110 < haversine_m(19.0, 72.0, 19.001, 72.0) < 112


def test_at_first_step_next_is_second():
    p = locate(19.07600, 72.87770, STEPS)
    assert p.status == "on_route"
    assert p.nearest_step == 1
    assert p.next_step == 2


def test_between_steps_2_and_3_heads_to_3():
    p = locate(19.07660, 72.87825, STEPS)
    assert p.status == "on_route"
    assert p.next_step == 3


def test_arrived_at_destination():
    p = locate(19.07691, 72.87861, STEPS)
    assert p.status == "arrived"
    assert p.next_step == 4


def test_far_away_is_off_route_and_guided_to_nearest():
    p = locate(19.0800, 72.8800, STEPS)  # ~500 m away
    assert p.status == "off_route"
    assert p.next_step == p.nearest_step


def test_before_route_start_heads_to_step_1():
    p = locate(19.07560, 72.87740, STEPS)  # ~50 m before step 1, behind it
    assert p.next_step == 1


def test_description_says_which_way_to_travel():
    """BUG-018: 'step 1 is 300 m to the east' was read as 'rider is east' and the AI
    sent riders the wrong way. The text must say the direction to TRAVEL."""
    west_of_route = locate(19.07600, 72.87770 - 0.0029, STEPS[:1])   # rider ~300 m west
    assert "TRAVEL EAST" in west_of_route.describe()
    assert "पूर्व" in west_of_route.describe()
    east_of_route = locate(19.07600, 72.87770 + 0.0015, STEPS[:1])   # rider ~160 m east
    assert "TRAVEL WEST" in east_of_route.describe()
    assert "160 m" in east_of_route.describe()                        # rounded to 10 m


def test_no_gps_points():
    p = locate(19.0, 72.0, [{"lat": None, "lng": None}])
    assert p.status == "no_steps"


def test_single_step_route():
    p = locate(19.0759, 72.8776, STEPS[:1])
    assert p.next_step == 1
