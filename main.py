# Interstate 75 W + 64x32 panel: clock + live subway arrivals in a 2x2 grid
#
#   +---------------------------+
#   | 3:42   Cloudy   41F       |   clock, weather, temperature
#   +-------------+-------------+
#   | (F) ^ 3 10  | (Q) ^ 2 9   |   ^ = Manhattan-bound
#   +-------------+-------------+
#   | (F) v 4 11  | (Q) v 6 14  |   v = Coney Island-bound
#   +-------------+-------------+
#   F = 18 Av, Q = Newkirk Plaza. Bright = next train, dim = the one after (minutes).
#   "--" means no train data (server down, or nothing scheduled).
#
# Edit the settings below, save to the board as main.py, and it runs on power-up.

import time, gc, network, ntptime
try:
    import requests
except ImportError:
    import urequests as requests
from interstate75 import Interstate75, DISPLAY_INTERSTATE75_64X32

WIFI_SSID = "your-wifi-name"
WIFI_PASSWORD = "your-wifi-password"
SERVER_URL = "https://your-app-name.onrender.com/"   # your translator's address
CHECK_EVERY = 30        # seconds between train checks
STALE_AFTER = 180       # show "--" if there's been no good data for this many seconds
NTP_EVERY = 6 * 3600    # re-sync the clock every 6 hours

i75 = Interstate75(display=DISPLAY_INTERSTATE75_64X32)
g = i75.display
g.set_font("bitmap6")
BLACK = g.create_pen(0, 0, 0)
WHITE = g.create_pen(230, 230, 230)
GRAY = g.create_pen(100, 100, 100)
CYAN = g.create_pen(0, 200, 255)
ARROW = g.create_pen(150, 150, 150)
SUN = g.create_pen(255, 200, 0)
MOON = g.create_pen(200, 200, 170)
CLOUD = g.create_pen(140, 140, 150)
RAIN = g.create_pen(60, 140, 255)
SNOW = g.create_pen(240, 240, 255)
BOLT = g.create_pen(255, 230, 0)
# MTA bullet colors: (circle, letter)
BULLETS = {
    "F": (g.create_pen(255, 99, 25), WHITE),
    "Q": (g.create_pen(252, 204, 10), BLACK),
}

# cell positions (x, y of top-left corner) and whether the arrow points up
CELLS = {
    ("F", "MAN"): (0, 8, True),   ("Q", "MAN"): (32, 8, True),
    ("F", "CI"):  (0, 20, False), ("Q", "CI"):  (32, 20, False),
}


def message(text):
    g.set_pen(BLACK)
    g.clear()
    g.set_pen(CYAN)
    g.text(text, 2, 13, 64, 1)
    i75.update(g)


wlan = network.WLAN(network.STA_IF)


def wifi_connect():
    # returns True once connected; gives up after ~20 seconds
    wlan.active(True)
    try:
        wlan.config(pm=0xa11140)   # turn off Wi-Fi power saving (more reliable)
    except Exception:
        pass
    if wlan.isconnected():
        return True
    wlan.connect(WIFI_SSID, WIFI_PASSWORD)
    for _ in range(40):
        if wlan.isconnected():
            return True
        time.sleep(0.5)
    return False


def set_clock():
    for _ in range(3):
        try:
            ntptime.settime()
            return True
        except Exception:
            time.sleep(1)
    return False


# Connect to Wi-Fi and set the clock
message("WiFi...")
while not wifi_connect():
    message("WiFi retry")
    wlan.disconnect()
message("Clock...")
clock_ok = set_clock()
clock_synced = time.ticks_ms()


def ny_offset(t):
    # New York time: -4 hours during daylight saving, -5 otherwise (switches automatically)
    year = time.localtime(t)[0]
    wd = time.localtime(time.mktime((year, 3, 8, 0, 0, 0, 0, 0)))[6]
    start = time.mktime((year, 3, 8 + (6 - wd) % 7, 7, 0, 0, 0, 0))
    wd = time.localtime(time.mktime((year, 11, 1, 0, 0, 0, 0, 0)))[6]
    end = time.mktime((year, 11, 1 + (6 - wd) % 7, 6, 0, 0, 0, 0))
    return -4 if start <= t < end else -5


def get_data():
    # returns the server's JSON, or None on any problem (never crashes the loop)
    r = None
    try:
        r = requests.get(SERVER_URL, timeout=10)
        if r.status_code != 200:
            return None
        data = r.json()
        return data if "rows" in data else None
    except Exception:
        return None
    finally:
        if r is not None:
            r.close()
        gc.collect()


def weather_word(code, day):
    # (words from longest to shortest, color) from Open-Meteo/WMO weather codes
    if code in (0, 1):
        return (("Sunny", "Sun"), SUN) if day else (("Clear", "Clr"), MOON)
    if code in (2, 3):
        return ("Cloudy", "Cloud", "Cldy", "Cld"), CLOUD
    if code in (45, 48):
        return ("Foggy", "Fog"), CLOUD
    if code >= 95:
        return ("Storm", "Tstm", "Tst"), BOLT
    if code in (71, 73, 75, 77, 85, 86):
        return ("Snow", "Sno"), SNOW
    return ("Rain",), RAIN


def arrow(cx, top, up):
    # 3-pixel-wide arrow, 5 tall: tip, wings, then stem
    widths = [1, 3, 1, 1, 1]
    if not up:
        widths.reverse()
    g.set_pen(ARROW)
    for i, n in enumerate(widths):
        g.rectangle(cx - n // 2, top + i, n, 1)


rows = []
weather = None
fetched_at = time.ticks_ms()
last_check = time.ticks_add(time.ticks_ms(), -CHECK_EVERY * 1000)


def draw():
    g.set_pen(BLACK)
    g.clear()

    # top strip: clock on the left, temperature on the right, weather word between
    if clock_ok:
        t = time.time()
        h, m = time.localtime(t + ny_offset(t) * 3600)[3:5]
        clock = "{}:{:02d}".format(h % 12 or 12, m)
    else:
        clock = "--:--"
    g.set_pen(CYAN)
    g.text(clock, 0, 0, 64, 1)
    if weather:
        temp = "{}F".format(weather["temp"])
        tx = 64 - g.measure_text(temp, 1)
        g.set_pen(WHITE)
        g.text(temp, tx, 0, 64, 1)
        # longest word that fits, centered, keeping a 2-pixel gap on each side
        left = g.measure_text(clock, 1) + 2
        gap = tx - 2 - left
        words, color = weather_word(weather["code"], weather["day"])
        for word in words:
            w = g.measure_text(word, 1)
            if w <= gap:
                g.set_pen(color)
                g.text(word, left + (gap - w) // 2, 0, 64, 1)
                break

    # trains: minutes count down live between checks
    since = time.ticks_diff(time.ticks_ms(), fetched_at)
    stale = since > STALE_AFTER * 1000
    elapsed = since // 1000
    for row in rows:
        cell = CELLS.get((row["route"], row["label"]))
        if cell is None:
            continue
        x, y, up = cell

        # MTA-style bullet: colored circle with the line letter
        circle, letter = BULLETS.get(row["route"], (WHITE, BLACK))
        g.set_pen(circle)
        g.circle(x + 4, y + 5, 4)
        g.set_pen(letter)
        g.text(row["route"], x + 4 - (g.measure_text(row["route"], 1) - 1) // 2, y + 2, 32, 1)

        arrow(x + 11, y + 3, up)

        # next train (bright), small gap, the one after (dim). Trains that have
        # left (30+ seconds past) drop off so the next one moves up.
        mins = []
        if not stale:
            for s in row["secs"]:
                left_s = s - elapsed
                if left_s > -30 and left_s < 3600:
                    mins.append(str(max(0, left_s) // 60))
        tx, ty = x + 14, y + 2
        room = 31 - 14 if x == 0 else 32 - 14   # left cells keep a 1-pixel gap at the middle
        first = mins[0] if mins else "--"
        g.set_pen(WHITE)
        g.text(first, tx, ty, 32, 1)
        if len(mins) > 1:
            fw = g.measure_text(first, 1)
            if fw + 2 + g.measure_text(mins[1], 1) <= room:
                g.set_pen(GRAY)
                g.text(mins[1], tx + fw + 2, ty, 32, 1)

    i75.update(g)


while True:
    now = time.ticks_ms()
    if time.ticks_diff(now, last_check) >= CHECK_EVERY * 1000:
        last_check = now
        if not wlan.isconnected():
            wifi_connect()
        new = get_data()
        if new is not None:
            rows = new["rows"]
            weather = new.get("weather") or weather
            fetched_at = time.ticks_ms()
    # re-sync the clock every few hours (every minute until the first sync works)
    if time.ticks_diff(now, clock_synced) >= (NTP_EVERY if clock_ok else 60) * 1000:
        clock_synced = now
        clock_ok = set_clock() or clock_ok
    draw()
    time.sleep(1)
