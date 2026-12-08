# Translator: reads the MTA's live subway feeds and returns the next arrivals
# for the stops below, plus the current Brooklyn weather, as tiny JSON the LED board can read.
#
# Render settings:  Build command  pip install -r requirements.txt
#                   Start command  gunicorn server:app
import time
import requests
from flask import Flask, jsonify
from google.transit import gtfs_realtime_pb2

FEEDS = {
    "bdfm": "https://api-endpoint.mta.info/Dataservice/mtagtfsfeeds/nyct%2Fgtfs-bdfm",
    "nqrw": "https://api-endpoint.mta.info/Dataservice/mtagtfsfeeds/nyct%2Fgtfs-nqrw",
}

# (route, label shown on panel, feed, stop ID). N = Manhattan-bound, S = Coney Island-bound
WATCH = [
    ("F", "MAN", "bdfm", "F30N"),  # F at 18 Av, Manhattan-bound
    ("F", "CI",  "bdfm", "F30S"),  # F at 18 Av, Coney Island-bound
    ("Q", "MAN", "nqrw", "D31N"),  # Q at Newkirk Plaza, Manhattan-bound
    ("Q", "CI",  "nqrw", "D31S"),  # Q at Newkirk Plaza, Coney Island-bound
]

CACHE_SECONDS = 20      # re-read each feed at most this often
STALE_SECONDS = 300     # stop showing a feed's trains if it hasn't read OK for this long
WEATHER_SECONDS = 600   # weather changes slowly; check every 10 min
WEATHER_URL = ("https://api.open-meteo.com/v1/forecast?latitude=40.635&longitude=-73.96"
               "&current=temperature_2m,weather_code,is_day&temperature_unit=fahrenheit")

app = Flask(__name__)
# Per feed: when we last tried, when it last read OK, and arrival times (unix seconds)
# for each (route, stop). Absolute times, so "seconds away" is always worked out fresh.
_feeds = {name: {"tried": 0, "ok_at": 0, "times": {}} for name in FEEDS}
_weather = {"at": 0, "data": None}


def weather():
    now = time.time()
    if now - _weather["at"] > WEATHER_SECONDS:
        try:
            c = requests.get(WEATHER_URL, timeout=10).json()["current"]
            _weather["data"] = {"temp": round(c["temperature_2m"]),
                                "code": c["weather_code"], "day": c["is_day"]}
            _weather["at"] = now
        except Exception:
            _weather["at"] = now - WEATHER_SECONDS + 60  # keep last reading, retry in 1 min
    return _weather["data"]


def read_feed(name):
    r = requests.get(FEEDS[name], timeout=10)
    r.raise_for_status()
    msg = gtfs_realtime_pb2.FeedMessage()
    msg.ParseFromString(r.content)
    times = {(route, stop): [] for route, _, feed, stop in WATCH if feed == name}
    for e in msg.entity:
        if not e.HasField("trip_update"):
            continue
        # "FX" is the rush-hour express F; it still stops at 18 Av, so count it as F
        route = e.trip_update.trip.route_id.rstrip("X")
        for stu in e.trip_update.stop_time_update:
            key = (route, stu.stop_id)
            if key in times:
                t = stu.arrival.time or stu.departure.time
                if t:
                    times[key].append(t)
    return times


def refresh():
    now = time.time()
    for name, f in _feeds.items():
        if now - f["tried"] < CACHE_SECONDS:
            continue
        f["tried"] = now
        try:
            f["times"] = read_feed(name)
            f["ok_at"] = now
        except Exception as ex:
            app.logger.warning("feed %s failed: %s", name, ex)  # keep the last good read


@app.route("/")
def trains():
    refresh()
    now = time.time()
    if all(now - f["ok_at"] > STALE_SECONDS for f in _feeds.values()):
        return jsonify({"error": "no fresh train data"}), 502
    rows = []
    for route, label, feed, stop in WATCH:
        f = _feeds[feed]
        times = f["times"].get((route, stop), []) if now - f["ok_at"] <= STALE_SECONDS else []
        secs = sorted(max(0, int(t - now)) for t in times if t >= now - 30)[:3]
        rows.append({"route": route, "label": label, "secs": secs})
    return jsonify({"rows": rows, "weather": weather()})


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8000)
