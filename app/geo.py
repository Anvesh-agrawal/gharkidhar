"""Pure-Python geometry: where is the rider on the recorded route?

Works on a local flat-earth projection, which is accurate to well under a metre
at the scale of a neighbourhood (a few hundred metres).
"""
import math
from dataclasses import dataclass

EARTH_R = 6_371_000.0
ARRIVED_M = 20      # within this distance of the last step = at the door
OFF_ROUTE_M = 150   # farther than this from the route line = off route

DIRECTIONS_HI = ["उत्तर", "उत्तर-पूर्व", "पूर्व", "दक्षिण-पूर्व", "दक्षिण", "दक्षिण-पश्चिम", "पश्चिम", "उत्तर-पश्चिम"]
DIRECTIONS_EN = ["north", "north-east", "east", "south-east", "south", "south-west", "west", "north-west"]


def haversine_m(lat1, lng1, lat2, lng2) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_R * math.asin(math.sqrt(a))


def bearing_deg(lat1, lng1, lat2, lng2) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lng2 - lng1)
    x = math.sin(dl) * math.cos(p2)
    y = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return (math.degrees(math.atan2(x, y)) + 360) % 360


def compass(bearing: float) -> tuple[str, str]:
    i = int((bearing + 22.5) // 45) % 8
    return DIRECTIONS_EN[i], DIRECTIONS_HI[i]


def _xy(lat, lng, lat0, lng0):
    x = math.radians(lng - lng0) * EARTH_R * math.cos(math.radians(lat0))
    y = math.radians(lat - lat0) * EARTH_R
    return x, y


def _point_segment(p, a, b):
    """Distance from p to segment ab, and how far along ab (0..1) the closest point is."""
    ax, ay = a
    bx, by = b
    px, py = p
    dx, dy = bx - ax, by - ay
    L2 = dx * dx + dy * dy
    t = 0.0 if L2 == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / L2))
    cx, cy = ax + t * dx, ay + t * dy
    return math.hypot(px - cx, py - cy), t


@dataclass
class Position:
    status: str               # "arrived" | "on_route" | "off_route" | "no_steps"
    nearest_step: int         # 1-based step number closest to the rider
    next_step: int            # 1-based step the rider should head to next
    dist_to_next_m: float
    dist_off_route_m: float
    direction_en: str
    direction_hi: str

    def describe(self) -> str:
        if self.status == "no_steps":
            return "Route has no GPS points."
        if self.status == "arrived":
            return f"Rider is at the destination (step {self.next_step}), about {self.dist_to_next_m:.0f} m away."
        # BUG-018: "step 2 is 300 m to the east" was read by the model as "the rider is
        # east", and it told riders to go the WRONG way. State the action instead:
        # which direction the rider must TRAVEL.
        d = _round_m(self.dist_to_next_m)
        move = (f"To reach step {self.next_step}, the rider must TRAVEL {self.direction_en.upper()} "
                f"({self.direction_hi} दिशा में जाना है) for about {d} m.")
        if self.status == "off_route":
            return (f"Rider is OFF the route, about {_round_m(self.dist_off_route_m)} m away from it. {move}")
        return f"Rider is nearest to step {self.nearest_step}. {move}"


def _round_m(m: float) -> int:
    """Spoken distances: nearest 10 m (nearest 50 m beyond 300 m). GPS is ±10-50 m anyway."""
    step = 50 if m > 300 else 10
    return int(round(m / step) * step)


def locate(lat: float, lng: float, steps: list[dict]) -> Position:
    """steps: list of dicts with 'lat' and 'lng' in route order."""
    pts = [(s["lat"], s["lng"]) for s in steps if s.get("lat") is not None and s.get("lng") is not None]
    if not pts:
        return Position("no_steps", 0, 1, 0, 0, "", "")

    last = len(pts)
    d_last = haversine_m(lat, lng, *pts[-1])
    if d_last <= ARRIVED_M:
        b = bearing_deg(lat, lng, *pts[-1])
        en, hi = compass(b)
        return Position("arrived", last, last, d_last, 0, en, hi)

    dists = [haversine_m(lat, lng, *p) for p in pts]
    nearest = min(range(last), key=lambda i: dists[i]) + 1

    if last == 1:
        nxt, off = 1, dists[0]
    else:
        lat0, lng0 = pts[0]
        P = _xy(lat, lng, lat0, lng0)
        XY = [_xy(a, b, lat0, lng0) for a, b in pts]
        best = None
        for i in range(last - 1):
            d, t = _point_segment(P, XY[i], XY[i + 1])
            if best is None or d < best[0] - 0.5:
                best = (d, t, i)
        off, t, i = best
        # Rider is between step i+1 and i+2 (1-based). If they've basically reached
        # the end of this segment, the next target is the step after.
        nxt = i + 2
        if t >= 0.95 and nxt < last:
            nxt += 1
        # Before the very first step: head to step 1 first
        if i == 0 and t <= 0.05 and dists[0] > ARRIVED_M:
            nxt = 1

    status = "off_route" if off > OFF_ROUTE_M else "on_route"
    if status == "off_route":
        nxt = nearest
    tlat, tlng = pts[nxt - 1]
    b = bearing_deg(lat, lng, tlat, tlng)
    en, hi = compass(b)
    return Position(status, nearest, nxt, haversine_m(lat, lng, tlat, tlng), off, en, hi)
