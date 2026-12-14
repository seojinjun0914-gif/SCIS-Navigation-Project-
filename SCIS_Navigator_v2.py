#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""SCIS Hongqiao Campus Navigator | Python edition

Streamlit Cloud: select this file as the app main file. All assets are embedded.
To preview with Streamlit locally, run streamlit run SCIS_Hongqiao.py

In PyCharm, open this file and click Run. Python checks the map, builds
scis_site/index.html next to this script and opens it in your browser.
Python 3.9+ is enough. All resources are included. No pip install is needed.

For GitHub Pages, upload just the generated index.html to your repository root.
Keep this Python file as your editable source. Run it again after editing.

Optional commands in a terminal
    python3 SCIS_Hongqiao.py --build-only
    python3 SCIS_Hongqiao.py --check
    python3 SCIS_Hongqiao.py --route "Main Gate" "School Clinic"
    python3 SCIS_Hongqiao.py --route A303 C311 --avoid-bridge
    python3 SCIS_Hongqiao.py --route "Cafeteria" "Theater" --elevator

Python stores and validates the campus graph and can answer route queries
directly. The exported page uses that same graph in the browser, so it works
without a running Python process. The buildings are illustrative. Confirm
physical access, current room assignments and closures with the school.
"""

from __future__ import annotations

import argparse
import base64
import heapq
import json
import math
import os
from pathlib import Path
import re
import tempfile
import webbrowser


# 1. SETTINGS ---------------------------------------------------------------
# Edit these values, save, then run again. Saved language choices in the
# browser take precedence over the default for new visitors.
DEFAULT_LANGUAGE = "en"  # en, zh, fr, ko
THEME_COLOR = "#02255b"
OUTPUT_FOLDER = Path(__file__).resolve().parent / "scis_site"

# Optional custom display names. Use the four languages in this order
# English, Simplified Chinese, French, Korean. Keep internal names unchanged.
# To try an example, remove the leading # from the next line containing A205.
CUSTOM_LABELS = {
    # "A205": ("A205 · Music", "A205 · 音乐", "A205 · Musique", "A205 · 음악"),
}

# Search this file for the following names to edit other parts of the site.
#   POINTS =          room coordinates and path connections
#   WORDS_JS =        translations, names, icons and search terms
#   JOURNEY_JS =      directions and positions of the doors
#   ATLAS_JS =        floor diagrams
#   RENDER_JS =       buildings, paths, trees and five entrance views
#   APP_JS =          controls, saved locations and offline browser routing
#   STYLES =          layout and colors

# 2. PYTHON ROUTE PLANNER --------------------------------------------------
# Stable keys allow bookmarks saved in the previous version to keep working.
# The legacy spelling of the library is an internal identifier in the source map.
PLACE_NAMES = {
    "ENTRANCE": "A main entrance",
    "A PLAZA DOOR": "A Plaza exit",
    "B ENTRANCE": "B entrance",
    "C ENTRANCE": "C main entrance",
    "PLAZA": "Plaza",
    "SCHOOL CLINIC": "School Clinic",
    "LOWER SCHOOL LIBRATY": "Lower School Library",
    "CAFETERIA": "Cafeteria",
    "THEATER": "Theater",
    "CAFE": "Café",
    "PRACTICE": "Practice",
    "WELCOMECENTER": "Welcome Center",
    "US Gym": "Upper School Gym",
    "C223,227": "C223 / C227",
}


def point(key, xyz, rank, links):
    """Create one named graph point. Coordinates use the original map axes."""
    identity, level = key.rsplit("@", 1)
    building, kind, name = identity.split("-", 2)
    return dict(key=key, b=building, f=level, name=name,
                t="corridor" if kind == "corr" else kind,
                xyz=xyz, rank=rank, links=links)


def display_name(p):
    name = p["name"]
    if name in CUSTOM_LABELS:
        return CUSTOM_LABELS[name][0]
    return PLACE_NAMES.get(name, name)


def floor_name(level):
    return "LL" if level == "lowerLevel" else level[5:] + "F"


def resolve_place(query):
    """Accept a classroom, English name, full key or a name with @level1 / @LL."""
    query = query.strip()
    if query in GRAPH and GRAPH[query]["t"] == "classroom":
        return query
    name, _, wanted_floor = query.casefold().partition("@")
    name = name.strip()
    if name == "canteen":
        name = "cafeteria"
    for p in PLACES:
        if wanted_floor and wanted_floor.strip() not in (p["f"].casefold(), floor_name(p["f"]).casefold()):
            continue
        aliases = (p["name"], display_name(p), *CUSTOM_LABELS.get(p["name"], ()))
        if any(name == s.casefold() for s in aliases):
            return p["key"]
    raise ValueError(f"Unknown location {query!r}. Check its spelling in the directory.")


def shortest_tree(start, *, elevator=False, avoid_bridge=False):
    """Dijkstra's algorithm. Weights include a penalty for each floor change."""
    costs = {start: 0.0}
    previous = {}
    queue = [(0.0, GRAPH[start]["rank"], start)]
    while queue:
        cost, _, key = heapq.heappop(queue)
        if cost != costs[key]:
            continue
        here = GRAPH[key]
        if avoid_bridge and here["name"].startswith("connectToBuilding"):
            continue
        if elevator and here["b"] == "B" and here["t"] == "stair":
            continue
        if not elevator and here["t"] == "elevator":
            continue
        for adjacent, weight in here["links"].items():
            candidate = cost + weight
            if candidate < costs.get(adjacent, math.inf):
                costs[adjacent] = candidate
                previous[adjacent] = key
                heapq.heappush(queue, (candidate, GRAPH[adjacent]["rank"], adjacent))
    return previous


def trace(previous, start, end):
    path = [end]
    while path[-1] != start:
        if path[-1] not in previous:
            raise ValueError(f"No route from {start} to {end}.")
        path.append(previous[path[-1]])
    return path[::-1]


def find_route(origin, destination, *, elevator=False, avoid_bridge=False):
    """Return ordered point records, including corridor turns and landings.

    Example in Python
        route = find_route("Main Gate", "C219")
        for stop in route:
            print(stop["b"], stop["f"], stop["name"])
    """
    start, end = resolve_place(origin), resolve_place(destination)
    previous = shortest_tree(start, elevator=elevator, avoid_bridge=avoid_bridge)
    return [GRAPH[key] for key in trace(previous, start, end)]


def route_summary(path):
    """Give a short English description of the route for terminal users."""
    lines = []
    for i, p in enumerate(path):
        prior = path[i - 1] if i else None
        where = f'{p["b"]} {floor_name(p["f"])}'
        if prior and prior["b"] != p["b"]:
            if {prior["b"], p["b"]} == {"A", "C"}:
                lines.append("Cross the indoor bridge on 3F." if p["f"] == "level3"
                             else "Walk outside between the A and Plaza doors on 1F.")
            elif p["name"] == "C ENTRANCE":
                lines.append("Walk to the doors beneath the clock tower.")
            elif p["b"] == "Gate":
                lines.append("Cross the courtyard to the Main Gate.")
            else:
                lines.append("Cross the courtyard to Building " + p["b"] + ".")
        if p["name"] == "clockLobby-p0" and prior and prior["name"] == "C ENTRANCE" and i+1 < len(path):
            lines.append("Turn left in the lobby." if path[i+1]["xyz"][1] > 48
                         else "Turn right in the lobby.")
        if p["t"] == "classroom":
            label = display_name(p)
            if p["b"] != "Gate":
                label += " (" + where + ")"
            prefix = "Start at " if i == 0 else "Arrive at " if i == len(path)-1 else "Via "
            lines.append(prefix + label)
        elif p["t"] in ("stair", "elevator") and prior and prior["f"] != p["f"]:
            shaft = p["name"].replace("Stairs", "Stairs ").replace("Elevator", "Elevator ")
            lines.append(f"Take {shaft} to {where}.")
    return "\n".join(lines)


def validate_map(*, all_routes=False):
    """Catch invalid graph edits before generating the website."""
    if len(GRAPH) != len(POINTS):
        raise ValueError("Map keys must be unique.")
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", THEME_COLOR):
        raise ValueError("Use a six-digit hex color, for example #02255b.")
    if DEFAULT_LANGUAGE not in LANGUAGES:
        raise ValueError("Language must be en, zh, fr or ko.")
    for name, labels in CUSTOM_LABELS.items():
        if not any(p["name"] == name for p in PLACES):
            raise ValueError(f"Unknown place in CUSTOM_LABELS: {name}")
        if len(labels) != 4 or not all(isinstance(x, str) and x.strip() for x in labels):
            raise ValueError(f"Supply four translated names for {name}.")
    for key, p in GRAPH.items():
        if p["f"] not in PLANES.get(p["b"], {}) or p["t"] not in ("classroom", "corridor", "elevator", "stair"):
            raise ValueError(f"Invalid floor, building or point type at {key}")
        if len(p["xyz"]) != 3 or not all(map(math.isfinite, p["xyz"])):
            raise ValueError(f"Check the coordinates at {key}.")
        for neighbor, weight in p["links"].items():
            if neighbor not in GRAPH or not math.isfinite(weight) or weight < 0:
                raise ValueError(f"Check the path from {key} to {neighbor}.")
            other = GRAPH[neighbor]
            if other["links"].get(key) != weight:
                raise ValueError(f"Check the return path from {neighbor} to {key}.")
            if {p["b"], other["b"]} == {"A", "C"}:
                if p["f"] != other["f"] or p["f"] not in ("level1", "level3"):
                    raise ValueError("A and C meet outdoors on 1F or by bridge on 3F.")
    gate = resolve_place("Main Gate")
    center = resolve_place("C ENTRANCE")
    starts = [p["key"] for p in PLACES] if all_routes else [gate]
    checked = 0
    for elevator in (False, True):
        for closed in (False, True):
            for start in starts:
                prev = shortest_tree(start, elevator=elevator, avoid_bridge=closed)
                for end in PLACES:
                    if start == end["key"]:
                        continue
                    keys = trace(prev, start, end["key"])
                    if start == gate and end["b"] == "C" and keys[1] != center:
                        raise ValueError("Gate routes to C must use the clock tower entrance.")
                    if closed and any(GRAPH[k]["name"].startswith("connectToBuilding") for k in keys):
                        raise ValueError("A route used the bridge while it was closed.")
                    checked += 1
    return checked


# 3. STANDALONE WEBSITE EXPORT ---------------------------------------------
def js_data(value):
    """Encode map data for use in an inline script element."""
    return json.dumps(value, ensure_ascii=False, allow_nan=False,
                      separators=(",", ":")).replace("<", r"\u003c")


def build_html():
    """Build the complete, offline HTML page in memory from the Python data."""
    validate_map()
    campus = (MAP_PREAMBLE + "window.SCIS_MAP={planes:" + js_data(PLANES)
              + ",nodes:[\n" + ",\n".join("  " + js_data(p) for p in POINTS) + "\n]};\n")
    words = WORDS_JS
    for key, labels in CUSTOM_LABELS.items():
        words += ("{const k=" + js_data(key) + ",n=" + js_data(labels)
                  + ",p=poi[k]??[null,null,null,'DoorClosed',undefined,''];"
                    "poi[k]=[n[0],n[1],n[2],p[3],p[4],p[5],n[3]]}\n")
    controller = APP_JS.replace("storage.get('language',0)",
                                f"storage.get('language',{LANGUAGES.index(DEFAULT_LANGUAGE)})")
    scripts = (ICONS_JS, words, campus, JOURNEY_JS, ATLAS_JS, RENDER_JS, controller)
    blocks = "\n".join("<script>\n" + s + "\n</script>" for s in scripts)
    css = STYLES.replace("assets/400Regular.woff", "data:font/woff;base64," + FONT_REGULAR)
    css = css.replace("assets/700Bold.woff", "data:font/woff;base64," + FONT_BOLD)
    logo = LOGO_SVG.replace("#02255b", THEME_COLOR)
    favicon = base64.b64encode(logo.encode("utf-8")).decode("ascii")
    page = (DOCUMENT.replace("{{FAVICON}}", favicon)
            .replace("{{STYLES}}", css).replace("{{SCRIPTS}}", blocks))
    return page.replace("#02255b", THEME_COLOR)


def export_site(folder=None):
    """Write the finished homepage, keeping a backup if its contents changed."""
    html = build_html().encode("utf-8")
    directory = OUTPUT_FOLDER if folder is None else Path(folder).expanduser().resolve()
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / "index.html"
    if target.exists():
        old = target.read_bytes()
        if old == html:
            return target
        # Keep backups outside the website folder so they are not uploaded.
        with tempfile.NamedTemporaryFile(dir=directory.parent, prefix="scis_previous_",
                                         suffix=".html", delete=False) as backup:
            backup.write(old)
            print("Previous page saved at", backup.name)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=directory, delete=False) as f:
            temporary = Path(f.name)
            f.write(html)
        os.replace(temporary, target)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return target


def main(argv=None):
    parser = argparse.ArgumentParser(description="SCIS Hongqiao Campus Navigator")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--build-only", "--no-open", action="store_true",
                      help="create index.html without opening a browser")
    mode.add_argument("--route", nargs=2, metavar=("FROM", "TO"),
                      help='print a route, e.g. --route "Main Gate" "School Clinic"')
    mode.add_argument("--check", action="store_true", help="test all pairs and all four route settings")
    parser.add_argument("--output-dir", type=Path, help="folder to receive index.html")
    parser.add_argument("--elevator", action="store_true", help="use the Building B elevator for --route")
    parser.add_argument("--avoid-bridge", action="store_true", help="avoid the 3F bridge for --route")
    args = parser.parse_args(argv)
    try:
        if args.check:
            count = validate_map(all_routes=True)
            print(f"Checked {count:,} routes across {len(PLACES)} places.")
            return
        if args.route:
            path = find_route(*args.route, elevator=args.elevator, avoid_bridge=args.avoid_bridge)
            print(route_summary(path))
            return
        target = export_site(args.output_dir)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print("SCIS Hongqiao Campus Navigator")
    print("Website saved at", target)
    if not args.build_only:
        try:
            opened = webbrowser.open(target.as_uri(), new=2)
        except (OSError, webbrowser.Error):
            opened = False
        if not opened:
            print("Double-click the generated index.html to open it in your browser.")


# 4. EDITABLE CAMPUS DATA --------------------------------------------------
# A key combines building, type, name and level. The coordinate system is
# inherited from the SCIS map and does not use GPS. A 'classroom' is any
# selectable place, including the gate and the named entrances.
# Each point has (key, coordinates, rank for ties, links to nearby points).
# When changing a path, edit both endpoints with the same cost.
LANGUAGES = ("en", "zh", "fr", "ko")

PLANES = {'A': {'lowerLevel': [0, 40, 10, 60],
       'level1': [3, 42, 15, 55],
       'level2': [5, 40, 18, 60],
       'level3': [5, 40, 30, 75],
       'level4': [5, 45, 25, 75],
       'level5': [5, 45, 25, 75]},
 'B': {'lowerLevel': [0, 40, -80, -30], 'level1': [0, 40, -80, -30], 'level3': [0, 40, -80, -30]},
 'C': {'lowerLevel': [65, 110, 23, 73],
       'level1': [65, 110, 23, 73],
       'level2': [65, 110, 23, 73],
       'level3': [65, 110, 23, 73]},
 'Gate': {'level1': [-40, -20, -40, -20]}}

POINTS = [

    # A | lowerLevel
    point('A-classroom-A005@lowerLevel', [25, 30, -6], 126, {
        'A-corr-corridor1-p3@lowerLevel': 3.0,
    }),
    point('A-classroom-A008@lowerLevel', [25, 50, -6], 23, {
        'A-corr-corridor1-p7@lowerLevel': 3.0,
    }),
    point('A-classroom-A010@lowerLevel', [15, 50, -6], 173, {
        'A-corr-corridor2-p1@lowerLevel': 5.0,
    }),
    point('A-classroom-PRACTICE@lowerLevel', [20, 50, -6], 139, {
        'A-corr-corridor1-p7@lowerLevel': 2.0,
    }),
    point('A-stair-Stairs1@lowerLevel', [35, 30, -6], 239, {
        'A-corr-corridor1-p3@lowerLevel': 13.0,
        'A-stair-Stairs1@level1': 56.57583690279023,
    }),
    point('A-corr-corridor1-p0@lowerLevel', [22, 15, -6], 331, {
        'A-corr-corridor1-p1@lowerLevel': 5.0,
    }),
    point('A-corr-corridor1-p1@lowerLevel', [22, 20, -6], 90, {
        'A-corr-corridor1-p0@lowerLevel': 5.0,
        'A-corr-corridor1-p2@lowerLevel': 5.0,
    }),
    point('A-corr-corridor1-p2@lowerLevel', [22, 25, -6], 36, {
        'A-corr-corridor1-p1@lowerLevel': 5.0,
        'A-corr-corridor1-p3@lowerLevel': 5.0,
    }),
    point('A-corr-corridor1-p3@lowerLevel', [22, 30, -6], 257, {
        'A-corr-corridor1-p2@lowerLevel': 5.0,
        'A-corr-corridor1-p4@lowerLevel': 5.0,
        'A-classroom-A005@lowerLevel': 3.0,
        'A-stair-Stairs1@lowerLevel': 13.0,
    }),
    point('A-corr-corridor1-p4@lowerLevel', [22, 35, -6], 80, {
        'A-corr-corridor1-p3@lowerLevel': 5.0,
        'A-corr-corridor1-p5@lowerLevel': 5.0,
    }),
    point('A-corr-corridor1-p5@lowerLevel', [22, 40, -6], 106, {
        'A-corr-corridor1-p4@lowerLevel': 5.0,
        'A-corr-corridor1-p6@lowerLevel': 5.0,
    }),
    point('A-corr-corridor1-p6@lowerLevel', [22, 45, -6], 200, {
        'A-corr-corridor1-p5@lowerLevel': 5.0,
        'A-corr-corridor1-p7@lowerLevel': 5.0,
        'A-corr-corridor2-p2@lowerLevel': 2.0,
    }),
    point('A-corr-corridor1-p7@lowerLevel', [22, 50, -6], 102, {
        'A-corr-corridor1-p6@lowerLevel': 5.0,
        'A-classroom-A008@lowerLevel': 3.0,
        'A-classroom-PRACTICE@lowerLevel': 2.0,
    }),
    point('A-corr-corridor2-p0@lowerLevel', [10, 45, -6], 110, {
        'A-corr-corridor2-p1@lowerLevel': 5.0,
    }),
    point('A-corr-corridor2-p1@lowerLevel', [15, 45, -6], 333, {
        'A-corr-corridor2-p0@lowerLevel': 5.0,
        'A-corr-corridor2-p2@lowerLevel': 5.0,
        'A-classroom-A010@lowerLevel': 5.0,
    }),
    point('A-corr-corridor2-p2@lowerLevel', [20, 45, -6], 87, {
        'A-corr-corridor2-p1@lowerLevel': 5.0,
        'A-corr-corridor2-p3@lowerLevel': 5.0,
        'A-corr-corridor1-p6@lowerLevel': 2.0,
    }),
    point('A-corr-corridor2-p3@lowerLevel', [25, 45, -6], 30, {
        'A-corr-corridor2-p2@lowerLevel': 5.0,
        'A-corr-corridor2-p4@lowerLevel': 5.0,
    }),
    point('A-corr-corridor2-p4@lowerLevel', [30, 45, -6], 285, {
        'A-corr-corridor2-p3@lowerLevel': 5.0,
        'A-corr-corridor2-p5@lowerLevel': 5.0,
    }),
    point('A-corr-corridor2-p5@lowerLevel', [35, 45, -6], 75, {
        'A-corr-corridor2-p4@lowerLevel': 5.0,
    }),

    # A | level1
    point('A-classroom-CAFE@level1', [10, 30, -3], 337, {
        'A-corr-mainCorridor-p0@level1': 15.620499351813308,
    }),
    point('A-classroom-WELCOMECENTER@level1', [22, 40, -3], 71, {
        'A-corr-mainCorridor-p0@level1': 20.0,
    }),
    point('A-classroom-ENTRANCE@level1', [22, 18, -3], 143, {
        'A-corr-mainCorridor-p0@level1': 2.0,
        'Gate-classroom-Main Gate@level1': 55,
        'B-classroom-B ENTRANCE@level1': 59,
    }),
    point('A-stair-Stairs1@level1', [40, 20, -3], 142, {
        'A-corr-mainCorridor-p4@level1': 2.0,
        'A-stair-Stairs1@lowerLevel': 56.57583690279023,
        'A-stair-Stairs1@level2': 82.07106781186548,
    }),
    point('A-corr-mainCorridor-p0@level1', [22, 20, -3], 303, {
        'A-corr-mainCorridor-p1@level1': 5.0,
        'A-classroom-CAFE@level1': 15.620499351813308,
        'A-classroom-WELCOMECENTER@level1': 20.0,
        'A-classroom-ENTRANCE@level1': 2.0,
    }),
    point('A-corr-mainCorridor-p1@level1', [27, 20, -3], 315, {
        'A-corr-mainCorridor-p0@level1': 5.0,
        'A-corr-mainCorridor-p2@level1': 5.0,
    }),
    point('A-corr-mainCorridor-p2@level1', [32, 20, -3], 203, {
        'A-corr-mainCorridor-p1@level1': 5.0,
        'A-corr-mainCorridor-p3@level1': 5.0,
    }),
    point('A-corr-mainCorridor-p3@level1', [37, 20, -3], 255, {
        'A-corr-mainCorridor-p2@level1': 5.0,
        'A-corr-mainCorridor-p4@level1': 5.0,
    }),
    point('A-corr-mainCorridor-p4@level1', [42, 20, -3], 328, {
        'A-corr-mainCorridor-p3@level1': 5.0,
        'A-stair-Stairs1@level1': 2.0,
        'A-classroom-A PLAZA DOOR@level1': 4.5,
    }),

    # A | level2
    point('A-classroom-A205@level2', [30, 50, 2], 234, {
        'A-corr-corridor1-p4@level2': 5.0,
    }),
    point('A-classroom-A206@level2', [25, 50, 2], 201, {
        'A-corr-corridor2-p0@level2': 3.0,
    }),
    point('A-classroom-A207@level2', [20, 50, 2], 276, {
        'A-corr-corridor2-p0@level2': 2.0,
    }),
    point('A-classroom-A208@level2', [15, 50, 2], 174, {
        'A-corr-corridor1-p1@level2': 5.0,
    }),
    point('A-classroom-A203@level2', [25, 30, 2], 278, {
        'A-corr-corridor2-p4@level2': 3.0,
    }),
    point('A-classroom-A204@level2', [30, 30, 2], 159, {
        'A-corr-corridor2-p4@level2': 8.0,
    }),
    point('A-classroom-A210@level2', [15, 30, 2], 11, {
        'A-corr-corridor2-p4@level2': 7.0,
    }),
    point('A-classroom-A202@level2', [10, 20, 2], 207, {
        'A-corr-corridor2-p6@level2': 12.0,
    }),
    point('A-stair-Stairs1@level2', [35, 20, 2], 302, {
        'A-corr-corridor2-p6@level2': 13.0,
        'A-stair-Stairs1@level1': 82.07106781186548,
        'A-stair-Stairs1@level3': 87.24744871391589,
    }),
    point('A-corr-corridor1-p0@level2', [10, 45, 2], 121, {
        'A-corr-corridor1-p1@level2': 5.0,
    }),
    point('A-corr-corridor1-p1@level2', [15, 45, 2], 298, {
        'A-corr-corridor1-p0@level2': 5.0,
        'A-corr-corridor1-p2@level2': 5.0,
        'A-classroom-A208@level2': 5.0,
    }),
    point('A-corr-corridor1-p2@level2', [20, 45, 2], 245, {
        'A-corr-corridor1-p1@level2': 5.0,
        'A-corr-corridor1-p3@level2': 5.0,
        'A-corr-corridor2-p1@level2': 2.0,
    }),
    point('A-corr-corridor1-p3@level2', [25, 45, 2], 157, {
        'A-corr-corridor1-p2@level2': 5.0,
        'A-corr-corridor1-p4@level2': 5.0,
    }),
    point('A-corr-corridor1-p4@level2', [30, 45, 2], 202, {
        'A-corr-corridor1-p3@level2': 5.0,
        'A-corr-corridor1-p5@level2': 5.0,
        'A-classroom-A205@level2': 5.0,
    }),
    point('A-corr-corridor1-p5@level2', [35, 45, 2], 176, {
        'A-corr-corridor1-p4@level2': 5.0,
    }),
    point('A-corr-corridor2-p0@level2', [22, 50, 2], 259, {
        'A-corr-corridor2-p1@level2': 5.0,
        'A-classroom-A206@level2': 3.0,
        'A-classroom-A207@level2': 2.0,
    }),
    point('A-corr-corridor2-p1@level2', [22, 45, 2], 17, {
        'A-corr-corridor2-p0@level2': 5.0,
        'A-corr-corridor2-p2@level2': 5.0,
        'A-corr-corridor1-p2@level2': 2.0,
    }),
    point('A-corr-corridor2-p2@level2', [22, 40, 2], 113, {
        'A-corr-corridor2-p1@level2': 5.0,
        'A-corr-corridor2-p3@level2': 5.0,
    }),
    point('A-corr-corridor2-p3@level2', [22, 35, 2], 219, {
        'A-corr-corridor2-p2@level2': 5.0,
        'A-corr-corridor2-p4@level2': 5.0,
    }),
    point('A-corr-corridor2-p4@level2', [22, 30, 2], 253, {
        'A-corr-corridor2-p3@level2': 5.0,
        'A-corr-corridor2-p5@level2': 5.0,
        'A-classroom-A203@level2': 3.0,
        'A-classroom-A204@level2': 8.0,
        'A-classroom-A210@level2': 7.0,
    }),
    point('A-corr-corridor2-p5@level2', [22, 25, 2], 225, {
        'A-corr-corridor2-p4@level2': 5.0,
        'A-corr-corridor2-p6@level2': 5.0,
    }),
    point('A-corr-corridor2-p6@level2', [22, 20, 2], 31, {
        'A-corr-corridor2-p5@level2': 5.0,
        'A-classroom-A202@level2': 12.0,
        'A-stair-Stairs1@level2': 13.0,
    }),

    # A | level3
    point('A-classroom-A303@level3', [10, 60, 7], 132, {
        'A-corr-mainCorridor-p0@level3': 5.0,
    }),
    point('A-classroom-A304@level3', [20, 60, 7], 129, {
        'A-corr-mainCorridor-p2@level3': 5.0,
    }),
    point('A-classroom-A305@level3', [30, 60, 7], 101, {
        'A-corr-mainCorridor-p4@level3': 5.0,
    }),
    point('A-classroom-A306@level3', [30, 40, 7], 38, {
        'A-corr-corridor2-p4@level3': 5.0,
    }),
    point('A-classroom-A307@level3', [15, 30, 7], 162, {
        'A-corr-corridor2-p6@level3': 10.0,
    }),
    point('A-classroom-A308@level3', [15, 40, 7], 178, {
        'A-corr-corridor2-p4@level3': 10.0,
    }),
    point('A-classroom-A309@level3', [10, 40, 7], 254, {
        'A-corr-mainCorridor-p0@level3': 15.0,
    }),
    point('A-classroom-A310@level3', [10, 30, 7], 187, {
        'A-corr-corridor2-p6@level3': 15.0,
    }),
    point('A-stair-Stairs1@level3', [30, 30, 7], 295, {
        'A-corr-corridor2-p6@level3': 5.0,
        'A-stair-Stairs1@level2': 87.24744871391589,
        'A-stair-Stairs1@level4': 80.0,
    }),
    point('A-corr-mainCorridor-p0@level3', [10, 55, 7], 153, {
        'A-corr-mainCorridor-p1@level3': 5.0,
        'A-classroom-A303@level3': 5.0,
        'A-classroom-A309@level3': 15.0,
    }),
    point('A-corr-mainCorridor-p1@level3', [15, 55, 7], 39, {
        'A-corr-mainCorridor-p0@level3': 5.0,
        'A-corr-mainCorridor-p2@level3': 5.0,
    }),
    point('A-corr-mainCorridor-p2@level3', [20, 55, 7], 238, {
        'A-corr-mainCorridor-p1@level3': 5.0,
        'A-corr-mainCorridor-p3@level3': 5.0,
        'A-classroom-A304@level3': 5.0,
    }),
    point('A-corr-mainCorridor-p3@level3', [25, 55, 7], 291, {
        'A-corr-mainCorridor-p2@level3': 5.0,
        'A-corr-mainCorridor-p4@level3': 5.0,
        'A-corr-corridor2-p1@level3': 0.0,
    }),
    point('A-corr-mainCorridor-p4@level3', [30, 55, 7], 77, {
        'A-corr-mainCorridor-p3@level3': 5.0,
        'A-corr-mainCorridor-p5@level3': 5.0,
        'A-classroom-A305@level3': 5.0,
    }),
    point('A-corr-mainCorridor-p5@level3', [35, 55, 7], 244, {
        'A-corr-mainCorridor-p4@level3': 5.0,
        'A-corr-mainCorridor-p6@level3': 5.0,
    }),
    point('A-corr-mainCorridor-p6@level3', [40, 55, 7], 240, {
        'A-corr-mainCorridor-p5@level3': 5.0,
        'A-corr-connectToBuildingC-p0@level3': 27,
    }),
    point('A-corr-corridor2-p0@level3', [25, 60, 7], 1, {
        'A-corr-corridor2-p1@level3': 5.0,
    }),
    point('A-corr-corridor2-p1@level3', [25, 55, 7], 99, {
        'A-corr-corridor2-p0@level3': 5.0,
        'A-corr-corridor2-p2@level3': 5.0,
        'A-corr-mainCorridor-p3@level3': 0.0,
    }),
    point('A-corr-corridor2-p2@level3', [25, 50, 7], 100, {
        'A-corr-corridor2-p1@level3': 5.0,
        'A-corr-corridor2-p3@level3': 5.0,
    }),
    point('A-corr-corridor2-p3@level3', [25, 45, 7], 220, {
        'A-corr-corridor2-p2@level3': 5.0,
        'A-corr-corridor2-p4@level3': 5.0,
    }),
    point('A-corr-corridor2-p4@level3', [25, 40, 7], 72, {
        'A-corr-corridor2-p3@level3': 5.0,
        'A-corr-corridor2-p5@level3': 5.0,
        'A-classroom-A306@level3': 5.0,
        'A-classroom-A308@level3': 10.0,
    }),
    point('A-corr-corridor2-p5@level3', [25, 35, 7], 35, {
        'A-corr-corridor2-p4@level3': 5.0,
        'A-corr-corridor2-p6@level3': 5.0,
    }),
    point('A-corr-corridor2-p6@level3', [25, 30, 7], 339, {
        'A-corr-corridor2-p5@level3': 5.0,
        'A-classroom-A307@level3': 10.0,
        'A-classroom-A310@level3': 15.0,
        'A-stair-Stairs1@level3': 5.0,
    }),

    # A | level4
    point('A-classroom-A403@level4', [10, 60, 12], 209, {
        'A-corr-corridor1-p0@level4': 5.0,
    }),
    point('A-classroom-A404@level4', [15, 60, 12], 292, {
        'A-corr-corridor1-p1@level4': 5.0,
    }),
    point('A-classroom-A405@level4', [20, 60, 12], 138, {
        'A-corr-corridor1-p2@level4': 5.0,
    }),
    point('A-classroom-A406@level4', [25, 60, 12], 83, {
        'A-corr-corridor2-p0@level4': 2.0,
    }),
    point('A-classroom-A407@level4', [30, 60, 12], 341, {
        'A-corr-corridor2-p0@level4': 3.0,
    }),
    point('A-classroom-A408@level4', [35, 60, 12], 326, {
        'A-corr-corridor1-p5@level4': 5.0,
    }),
    point('A-classroom-A414@level4', [12, 40, 12], 13, {
        'A-corr-corridor2-p4@level4': 15.0,
    }),
    point('A-classroom-A413@level4', [16, 40, 12], 213, {
        'A-corr-corridor2-p4@level4': 11.0,
    }),
    point('A-classroom-A412@level4', [20, 40, 12], 277, {
        'A-corr-corridor2-p4@level4': 7.0,
    }),
    point('A-classroom-A410@level4', [30, 40, 12], 335, {
        'A-corr-corridor2-p4@level4': 3.0,
    }),
    point('A-classroom-A409@level4', [35, 40, 12], 74, {
        'A-corr-corridor2-p4@level4': 8.0,
    }),
    point('A-classroom-A415@level4', [12, 30, 12], 12, {
        'A-corr-corridor2-p6@level4': 15.0,
    }),
    point('A-classroom-A411@level4', [17, 30, 12], 251, {
        'A-corr-corridor2-p6@level4': 10.0,
    }),
    point('A-stair-Stairs1@level4', [30, 30, 12], 194, {
        'A-corr-corridor2-p6@level4': 3.0,
        'A-stair-Stairs1@level3': 80.0,
        'A-stair-Stairs1@level5': 80.0,
    }),
    point('A-corr-corridor1-p0@level4', [10, 55, 12], 199, {
        'A-corr-corridor1-p1@level4': 5.0,
        'A-classroom-A403@level4': 5.0,
    }),
    point('A-corr-corridor1-p1@level4', [15, 55, 12], 206, {
        'A-corr-corridor1-p0@level4': 5.0,
        'A-corr-corridor1-p2@level4': 5.0,
        'A-classroom-A404@level4': 5.0,
    }),
    point('A-corr-corridor1-p2@level4', [20, 55, 12], 40, {
        'A-corr-corridor1-p1@level4': 5.0,
        'A-corr-corridor1-p3@level4': 5.0,
        'A-classroom-A405@level4': 5.0,
    }),
    point('A-corr-corridor1-p3@level4', [25, 55, 12], 269, {
        'A-corr-corridor1-p2@level4': 5.0,
        'A-corr-corridor1-p4@level4': 5.0,
        'A-corr-corridor2-p1@level4': 2.0,
    }),
    point('A-corr-corridor1-p4@level4', [30, 55, 12], 169, {
        'A-corr-corridor1-p3@level4': 5.0,
        'A-corr-corridor1-p5@level4': 5.0,
    }),
    point('A-corr-corridor1-p5@level4', [35, 55, 12], 222, {
        'A-corr-corridor1-p4@level4': 5.0,
        'A-corr-corridor1-p6@level4': 5.0,
        'A-classroom-A408@level4': 5.0,
    }),
    point('A-corr-corridor1-p6@level4', [40, 55, 12], 312, {
        'A-corr-corridor1-p5@level4': 5.0,
    }),
    point('A-corr-corridor2-p0@level4', [27, 60, 12], 163, {
        'A-corr-corridor2-p1@level4': 5.0,
        'A-classroom-A406@level4': 2.0,
        'A-classroom-A407@level4': 3.0,
    }),
    point('A-corr-corridor2-p1@level4', [27, 55, 12], 41, {
        'A-corr-corridor2-p0@level4': 5.0,
        'A-corr-corridor2-p2@level4': 5.0,
        'A-corr-corridor1-p3@level4': 2.0,
    }),
    point('A-corr-corridor2-p2@level4', [27, 50, 12], 325, {
        'A-corr-corridor2-p1@level4': 5.0,
        'A-corr-corridor2-p3@level4': 5.0,
    }),
    point('A-corr-corridor2-p3@level4', [27, 45, 12], 43, {
        'A-corr-corridor2-p2@level4': 5.0,
        'A-corr-corridor2-p4@level4': 5.0,
    }),
    point('A-corr-corridor2-p4@level4', [27, 40, 12], 70, {
        'A-corr-corridor2-p3@level4': 5.0,
        'A-corr-corridor2-p5@level4': 5.0,
        'A-classroom-A414@level4': 15.0,
        'A-classroom-A413@level4': 11.0,
        'A-classroom-A412@level4': 7.0,
        'A-classroom-A410@level4': 3.0,
        'A-classroom-A409@level4': 8.0,
    }),
    point('A-corr-corridor2-p5@level4', [27, 35, 12], 236, {
        'A-corr-corridor2-p4@level4': 5.0,
        'A-corr-corridor2-p6@level4': 5.0,
    }),
    point('A-corr-corridor2-p6@level4', [27, 30, 12], 300, {
        'A-corr-corridor2-p5@level4': 5.0,
        'A-classroom-A415@level4': 15.0,
        'A-classroom-A411@level4': 10.0,
        'A-stair-Stairs1@level4': 3.0,
    }),

    # A | level5
    point('A-classroom-US Gym@level5', [10, 30, 17], 214, {
        'A-corr-corridor1-p0@level5': 25.0,
    }),
    point('A-stair-Stairs1@level5', [30, 30, 17], 54, {
        'A-corr-corridor1-p4@level5': 25.0,
        'A-stair-Stairs1@level4': 80.0,
    }),
    point('A-corr-corridor1-p0@level5', [10, 55, 17], 307, {
        'A-corr-corridor1-p1@level5': 5.0,
        'A-classroom-US Gym@level5': 25.0,
    }),
    point('A-corr-corridor1-p1@level5', [15, 55, 17], 130, {
        'A-corr-corridor1-p0@level5': 5.0,
        'A-corr-corridor1-p2@level5': 5.0,
    }),
    point('A-corr-corridor1-p2@level5', [20, 55, 17], 18, {
        'A-corr-corridor1-p1@level5': 5.0,
        'A-corr-corridor1-p3@level5': 5.0,
    }),
    point('A-corr-corridor1-p3@level5', [25, 55, 17], 215, {
        'A-corr-corridor1-p2@level5': 5.0,
        'A-corr-corridor1-p4@level5': 5.0,
    }),
    point('A-corr-corridor1-p4@level5', [30, 55, 17], 0, {
        'A-corr-corridor1-p3@level5': 5.0,
        'A-corr-corridor1-p5@level5': 5.0,
        'A-stair-Stairs1@level5': 25.0,
    }),
    point('A-corr-corridor1-p5@level5', [35, 55, 17], 294, {
        'A-corr-corridor1-p4@level5': 5.0,
        'A-corr-corridor1-p6@level5': 5.0,
    }),
    point('A-corr-corridor1-p6@level5', [40, 55, 17], 160, {
        'A-corr-corridor1-p5@level5': 5.0,
    }),

    # B | lowerLevel
    point('B-classroom-CAFETERIA@lowerLevel', [10, -70, -9], 267, {
        'B-corr-corridor1-p0@lowerLevel': 12.0,
    }),
    point('B-elevator-ElevatorB1@lowerLevel', [31, -60, -9], 117, {
        'B-elevator-ElevatorB1@level1': 96.0,
        'B-corr-corridor1-p2@lowerLevel': 9.0,
    }),
    point('B-stair-StairsB1@lowerLevel', [35, -60, -9], 230, {
        'B-stair-StairsB1@level1': 96.0,
        'B-corr-corridor1-p2@lowerLevel': 13.0,
    }),
    point('B-stair-StairsB2@lowerLevel', [5, -60, -9], 61, {
        'B-stair-StairsB2@level1': 96.0,
        'B-corr-corridor1-p2@lowerLevel': 17.0,
    }),
    point('B-corr-corridor1-p0@lowerLevel', [22, -70, -9], 124, {
        'B-corr-corridor1-p1@lowerLevel': 5.0,
        'B-classroom-CAFETERIA@lowerLevel': 12.0,
    }),
    point('B-corr-corridor1-p1@lowerLevel', [22, -65, -9], 131, {
        'B-corr-corridor1-p0@lowerLevel': 5.0,
        'B-corr-corridor1-p2@lowerLevel': 5.0,
    }),
    point('B-corr-corridor1-p2@lowerLevel', [22, -60, -9], 122, {
        'B-corr-corridor1-p1@lowerLevel': 5.0,
        'B-corr-corridor1-p3@lowerLevel': 5.0,
        'B-stair-StairsB1@lowerLevel': 13.0,
        'B-stair-StairsB2@lowerLevel': 17.0,
        'B-elevator-ElevatorB1@lowerLevel': 9.0,
    }),
    point('B-corr-corridor1-p3@lowerLevel', [22, -55, -9], 68, {
        'B-corr-corridor1-p2@lowerLevel': 5.0,
        'B-corr-corridor1-p4@lowerLevel': 5.0,
    }),
    point('B-corr-corridor1-p4@lowerLevel', [22, -50, -9], 114, {
        'B-corr-corridor1-p3@lowerLevel': 5.0,
    }),

    # B | level1
    point('B-classroom-CAFETERIA@level1', [10, -70, -3], 73, {
        'B-corr-corridor1-p0@level1': 12.0,
    }),
    point('B-elevator-ElevatorB1@level1', [31, -60, -3], 166, {
        'B-elevator-ElevatorB1@lowerLevel': 96.0,
        'B-elevator-ElevatorB1@level3': 80.0,
        'B-corr-corridor1-p2@level1': 9.0,
    }),
    point('B-stair-StairsB1@level1', [35, -60, -3], 308, {
        'B-stair-StairsB1@lowerLevel': 96.0,
        'B-stair-StairsB1@level3': 80.0,
        'B-corr-corridor1-p2@level1': 13.0,
    }),
    point('B-stair-StairsB2@level1', [5, -60, -3], 88, {
        'B-stair-StairsB2@lowerLevel': 96.0,
        'B-stair-StairsB2@level3': 80.0,
        'B-corr-corridor1-p2@level1': 17.0,
    }),
    point('B-corr-corridor1-p0@level1', [22, -70, -3], 242, {
        'B-corr-corridor1-p1@level1': 5.0,
        'B-classroom-CAFETERIA@level1': 12.0,
    }),
    point('B-corr-corridor1-p1@level1', [22, -65, -3], 252, {
        'B-corr-corridor1-p0@level1': 5.0,
        'B-corr-corridor1-p2@level1': 5.0,
    }),
    point('B-corr-corridor1-p2@level1', [22, -60, -3], 195, {
        'B-corr-corridor1-p1@level1': 5.0,
        'B-corr-corridor1-p3@level1': 5.0,
        'B-stair-StairsB1@level1': 13.0,
        'B-stair-StairsB2@level1': 17.0,
        'B-elevator-ElevatorB1@level1': 9.0,
    }),
    point('B-corr-corridor1-p3@level1', [22, -55, -3], 229, {
        'B-corr-corridor1-p2@level1': 5.0,
        'B-corr-corridor1-p4@level1': 5.0,
    }),
    point('B-corr-corridor1-p4@level1', [22, -50, -3], 9, {
        'B-corr-corridor1-p3@level1': 5.0,
        'B-classroom-B ENTRANCE@level1': 20,
    }),

    # B | level3
    point('B-classroom-THEATER@level3', [10, -70, 2], 62, {
        'B-corr-corridor1-p0@level3': 12.0,
    }),
    point('B-elevator-ElevatorB1@level3', [31, -60, 2], 189, {
        'B-elevator-ElevatorB1@level1': 80.0,
        'B-corr-corridor1-p2@level3': 9.0,
    }),
    point('B-stair-StairsB1@level3', [35, -60, 2], 241, {
        'B-stair-StairsB1@level1': 80.0,
        'B-corr-corridor1-p2@level3': 13.0,
    }),
    point('B-stair-StairsB2@level3', [5, -60, 2], 5, {
        'B-stair-StairsB2@level1': 80.0,
        'B-corr-corridor1-p2@level3': 17.0,
    }),
    point('B-corr-corridor1-p0@level3', [22, -70, 2], 336, {
        'B-corr-corridor1-p1@level3': 5.0,
        'B-classroom-THEATER@level3': 12.0,
    }),
    point('B-corr-corridor1-p1@level3', [22, -65, 2], 184, {
        'B-corr-corridor1-p0@level3': 5.0,
        'B-corr-corridor1-p2@level3': 5.0,
    }),
    point('B-corr-corridor1-p2@level3', [22, -60, 2], 322, {
        'B-corr-corridor1-p1@level3': 5.0,
        'B-corr-corridor1-p3@level3': 5.0,
        'B-stair-StairsB1@level3': 13.0,
        'B-stair-StairsB2@level3': 17.0,
        'B-elevator-ElevatorB1@level3': 9.0,
    }),
    point('B-corr-corridor1-p3@level3', [22, -55, 2], 112, {
        'B-corr-corridor1-p2@level3': 5.0,
        'B-corr-corridor1-p4@level3': 5.0,
    }),
    point('B-corr-corridor1-p4@level3', [22, -50, 2], 274, {
        'B-corr-corridor1-p3@level3': 5.0,
    }),

    # C | lowerLevel
    point('C-classroom-C009@lowerLevel', [66, 60, -9], 249, {
        'C-corr-corridor1-p0@lowerLevel': 2.0,
    }),
    point('C-classroom-C011@lowerLevel', [70, 60, -9], 227, {
        'C-corr-corridor1-p1@lowerLevel': 2.0,
    }),
    point('C-classroom-C013@lowerLevel', [75, 60, -9], 235, {
        'C-corr-corridor1-p2@lowerLevel': 2.0,
    }),
    point('C-classroom-C015@lowerLevel', [85, 60, -9], 26, {
        'C-corr-corridor1-p4@lowerLevel': 2.0,
    }),
    point('C-classroom-C017@lowerLevel', [90, 60, -9], 92, {
        'C-corr-corridor1-p5@lowerLevel': 2.0,
    }),
    point('C-classroom-C019AB@lowerLevel', [100, 60, -9], 4, {
        'C-corr-corridor1-p7@lowerLevel': 2.0,
    }),
    point('C-classroom-C021@lowerLevel', [100, 48, -9], 304, {
        'C-corr-corridor2-p2@lowerLevel': 3.605551275463989,
    }),
    point('C-classroom-C025@lowerLevel', [100, 34, -9], 181, {
        'C-corr-corridor2-p5@lowerLevel': 3.1622776601683795,
    }),
    point('C-classroom-C020@lowerLevel', [90, 48, -9], 208, {
        'C-corr-corridor2-p2@lowerLevel': 7.280109889280518,
    }),
    point('C-classroom-C024@lowerLevel', [90, 34, -9], 248, {
        'C-corr-corridor2-p5@lowerLevel': 7.0710678118654755,
    }),
    point('C-classroom-C007@lowerLevel', [66, 48, -9], 146, {
        'C-corr-corridor3-p2@lowerLevel': 2.8284271247461903,
    }),
    point('C-classroom-C005@lowerLevel', [66, 42, -9], 168, {
        'C-corr-corridor3-p4@lowerLevel': 2.8284271247461903,
    }),
    point('C-classroom-C003@lowerLevel', [66, 34, -9], 287, {
        'C-corr-corridor3-p5@lowerLevel': 2.23606797749979,
    }),
    point('C-classroom-C001@lowerLevel', [66, 26, -9], 119, {
        'C-corr-corridor3-p6@lowerLevel': 4.47213595499958,
    }),
    point('C-classroom-C006@lowerLevel', [72, 42, -9], 250, {
        'C-corr-corridor3-p4@lowerLevel': 4.47213595499958,
    }),
    point('C-classroom-C004@lowerLevel', [72, 34, -9], 237, {
        'C-corr-corridor3-p5@lowerLevel': 4.123105625617661,
    }),
    point('C-classroom-C002@lowerLevel', [72, 26, -9], 258, {
        'C-corr-corridor3-p6@lowerLevel': 5.656854249492381,
    }),
    point('C-classroom-C012@lowerLevel', [75, 48, -9], 261, {
        'C-corr-corridor3-p2@lowerLevel': 7.280109889280518,
    }),
    point('C-stair-Stairs2@lowerLevel', [98, 26, -9], 268, {
        'C-stair-Stairs2@level1': 96.0,
        'C-corr-corridor2-p6@lowerLevel': 4.123105625617661,
    }),
    point('C-stair-Stairs3@lowerLevel', [68, 60, -9], 15, {
        'C-stair-Stairs3@level1': 96.0,
        'C-corr-corridor3-p0@lowerLevel': 0.0,
    }),
    point('C-stair-Stairs4@lowerLevel', [98, 60, -9], 175, {
        'C-stair-Stairs4@level1': 96.0,
        'C-corr-corridor2-p0@lowerLevel': 1.0,
    }),
    point('C-stair-Stairs5@lowerLevel', [68, 26, -9], 182, {
        'C-stair-Stairs5@level1': 96.0,
        'C-corr-corridor3-p6@lowerLevel': 4.0,
    }),
    point('C-corr-corridor1-p0@lowerLevel', [66, 58, -9], 3, {
        'C-corr-corridor1-p1@lowerLevel': 4.0,
        'C-corr-corridor3-p0@lowerLevel': 2.8284271247461903,
        'C-classroom-C009@lowerLevel': 2.0,
    }),
    point('C-corr-corridor1-p1@lowerLevel', [70, 58, -9], 270, {
        'C-corr-corridor1-p0@lowerLevel': 4.0,
        'C-corr-corridor1-p2@lowerLevel': 5.0,
        'C-corr-corridor3-p0@lowerLevel': 2.8284271247461903,
        'C-classroom-C011@lowerLevel': 2.0,
    }),
    point('C-corr-corridor1-p2@lowerLevel', [75, 58, -9], 144, {
        'C-corr-corridor1-p1@lowerLevel': 5.0,
        'C-corr-corridor1-p3@lowerLevel': 5.0,
        'C-classroom-C013@lowerLevel': 2.0,
    }),
    point('C-corr-corridor1-p3@lowerLevel', [80, 58, -9], 98, {
        'C-corr-corridor1-p2@lowerLevel': 5.0,
        'C-corr-corridor1-p4@lowerLevel': 5.0,
    }),
    point('C-corr-corridor1-p4@lowerLevel', [85, 58, -9], 84, {
        'C-corr-corridor1-p3@lowerLevel': 5.0,
        'C-corr-corridor1-p5@lowerLevel': 5.0,
        'C-classroom-C015@lowerLevel': 2.0,
    }),
    point('C-corr-corridor1-p5@lowerLevel', [90, 58, -9], 78, {
        'C-corr-corridor1-p4@lowerLevel': 5.0,
        'C-corr-corridor1-p6@lowerLevel': 5.0,
        'C-classroom-C017@lowerLevel': 2.0,
    }),
    point('C-corr-corridor1-p6@lowerLevel', [95, 58, -9], 150, {
        'C-corr-corridor1-p5@lowerLevel': 5.0,
        'C-corr-corridor1-p7@lowerLevel': 5.0,
        'C-corr-corridor2-p0@lowerLevel': 2.8284271247461903,
    }),
    point('C-corr-corridor1-p7@lowerLevel', [100, 58, -9], 246, {
        'C-corr-corridor1-p6@lowerLevel': 5.0,
        'C-classroom-C019AB@lowerLevel': 2.0,
    }),
    point('C-corr-corridor2-p0@lowerLevel', [97, 60, -9], 42, {
        'C-corr-corridor2-p1@lowerLevel': 5.0,
        'C-corr-corridor1-p6@lowerLevel': 2.8284271247461903,
        'C-stair-Stairs4@lowerLevel': 1.0,
    }),
    point('C-corr-corridor2-p1@lowerLevel', [97, 55, -9], 93, {
        'C-corr-corridor2-p0@lowerLevel': 5.0,
        'C-corr-corridor2-p2@lowerLevel': 5.0,
    }),
    point('C-corr-corridor2-p2@lowerLevel', [97, 50, -9], 283, {
        'C-corr-corridor2-p1@lowerLevel': 5.0,
        'C-corr-corridor2-p3@lowerLevel': 5.0,
        'C-classroom-C021@lowerLevel': 3.605551275463989,
        'C-classroom-C020@lowerLevel': 7.280109889280518,
    }),
    point('C-corr-corridor2-p3@lowerLevel', [97, 45, -9], 109, {
        'C-corr-corridor2-p2@lowerLevel': 5.0,
        'C-corr-corridor2-p4@lowerLevel': 5.0,
    }),
    point('C-corr-corridor2-p4@lowerLevel', [97, 40, -9], 14, {
        'C-corr-corridor2-p3@lowerLevel': 5.0,
        'C-corr-corridor2-p5@lowerLevel': 5.0,
    }),
    point('C-corr-corridor2-p5@lowerLevel', [97, 35, -9], 44, {
        'C-corr-corridor2-p4@lowerLevel': 5.0,
        'C-corr-corridor2-p6@lowerLevel': 5.0,
        'C-classroom-C025@lowerLevel': 3.1622776601683795,
        'C-classroom-C024@lowerLevel': 7.0710678118654755,
    }),
    point('C-corr-corridor2-p6@lowerLevel', [97, 30, -9], 63, {
        'C-corr-corridor2-p5@lowerLevel': 5.0,
        'C-stair-Stairs2@lowerLevel': 4.123105625617661,
    }),
    point('C-corr-corridor3-p0@lowerLevel', [68, 60, -9], 212, {
        'C-corr-corridor3-p1@lowerLevel': 5.0,
        'C-corr-corridor1-p0@lowerLevel': 2.8284271247461903,
        'C-corr-corridor1-p1@lowerLevel': 2.8284271247461903,
        'C-stair-Stairs3@lowerLevel': 0.0,
    }),
    point('C-corr-corridor3-p1@lowerLevel', [68, 55, -9], 299, {
        'C-corr-corridor3-p0@lowerLevel': 5.0,
        'C-corr-corridor3-p2@lowerLevel': 5.0,
    }),
    point('C-corr-corridor3-p2@lowerLevel', [68, 50, -9], 156, {
        'C-corr-corridor3-p1@lowerLevel': 5.0,
        'C-corr-corridor3-p3@lowerLevel': 5.0,
        'C-classroom-C007@lowerLevel': 2.8284271247461903,
        'C-classroom-C012@lowerLevel': 7.280109889280518,
    }),
    point('C-corr-corridor3-p3@lowerLevel', [68, 45, -9], 296, {
        'C-corr-corridor3-p2@lowerLevel': 5.0,
        'C-corr-corridor3-p4@lowerLevel': 5.0,
    }),
    point('C-corr-corridor3-p4@lowerLevel', [68, 40, -9], 271, {
        'C-corr-corridor3-p3@lowerLevel': 5.0,
        'C-corr-corridor3-p5@lowerLevel': 5.0,
        'C-classroom-C005@lowerLevel': 2.8284271247461903,
        'C-classroom-C006@lowerLevel': 4.47213595499958,
    }),
    point('C-corr-corridor3-p5@lowerLevel', [68, 35, -9], 228, {
        'C-corr-corridor3-p4@lowerLevel': 5.0,
        'C-corr-corridor3-p6@lowerLevel': 5.0,
        'C-classroom-C003@lowerLevel': 2.23606797749979,
        'C-classroom-C004@lowerLevel': 4.123105625617661,
    }),
    point('C-corr-corridor3-p6@lowerLevel', [68, 30, -9], 140, {
        'C-corr-corridor3-p5@lowerLevel': 5.0,
        'C-classroom-C001@lowerLevel': 4.47213595499958,
        'C-classroom-C002@lowerLevel': 5.656854249492381,
        'C-stair-Stairs5@lowerLevel': 4.0,
    }),

    # C | level1
    point('C-classroom-PLAZA@level1', [66, 68, -3], 152, {
        'C-corr-corridor3-p0@level1': 8.246211251235321,
        'C-corr-plazaDoors-p0@level1': 3,
    }),
    point('C-classroom-C109@level1', [72, 60, -3], 6, {
        'C-corr-corridor1-p1@level1': 2.8284271247461903,
    }),
    point('C-classroom-C111@level1', [77, 60, -3], 25, {
        'C-corr-corridor1-p2@level1': 2.8284271247461903,
    }),
    point('C-classroom-C113@level1', [82, 60, -3], 317, {
        'C-corr-corridor1-p3@level1': 2.8284271247461903,
    }),
    point('C-classroom-C115@level1', [87, 60, -3], 232, {
        'C-corr-corridor1-p4@level1': 2.8284271247461903,
    }),
    point('C-classroom-C117@level1', [90, 60, -3], 134, {
        'C-corr-corridor1-p5@level1': 2.0,
    }),
    point('C-classroom-C119@level1', [100, 60, -3], 342, {
        'C-corr-corridor1-p7@level1': 2.0,
    }),
    point('C-classroom-C129@level1', [100, 48, -3], 116, {
        'C-corr-corridor2-p2@level1': 3.605551275463989,
    }),
    point('C-classroom-C131@level1', [100, 40, -3], 154, {
        'C-corr-corridor2-p4@level1': 3.0,
    }),
    point('C-classroom-C133@level1', [100, 32, -3], 318, {
        'C-corr-corridor2-p6@level1': 3.605551275463989,
    }),
    point('C-classroom-C135@level1', [100, 24, -3], 309, {
        'C-corr-corridor2-p6@level1': 6.708203932499369,
    }),
    point('C-classroom-C134@level1', [90, 40, -3], 46, {
        'C-corr-corridor2-p4@level1': 7.0,
    }),
    point('C-classroom-C138@level1', [90, 24, -3], 177, {
        'C-corr-corridor2-p6@level1': 9.219544457292887,
    }),
    point('C-classroom-SCHOOL CLINIC@level1', [66, 26, -3], 313, {
        'C-corr-corridor3-p7@level1': 2.0,
    }),
    point('C-classroom-LOWER SCHOOL LIBRATY@level1', [72, 26, -3], 51, {
        'C-corr-corridor3-p7@level1': 4.0,
    }),
    point('C-classroom-C112@level1', [77, 48, -3], 104, {
        'C-corr-corridor3-p2@level1': 9.219544457292887,
    }),
    point('C-classroom-C114@level1', [82, 48, -3], 79, {
        'C-corr-corridor1-p3@level1': 10.198039027185569,
    }),
    point('C-classroom-C116@level1', [84, 48, -3], 282, {
        'C-corr-corridor1-p4@level1': 10.04987562112089,
    }),
    point('C-stair-Stairs2@level1', [98, 26, -3], 338, {
        'C-stair-Stairs2@lowerLevel': 96.0,
        'C-stair-Stairs2@level2': 80.0,
        'C-corr-corridor2-p6@level1': 4.123105625617661,
    }),
    point('C-stair-Stairs3@level1', [68, 60, -3], 281, {
        'C-stair-Stairs3@lowerLevel': 96.0,
        'C-stair-Stairs3@level2': 80.0,
        'C-corr-corridor3-p0@level1': 0.0,
    }),
    point('C-stair-Stairs4@level1', [98, 60, -3], 180, {
        'C-stair-Stairs4@lowerLevel': 96.0,
        'C-stair-Stairs4@level2': 80.0,
        'C-corr-corridor2-p0@level1': 1.0,
    }),
    point('C-stair-Stairs5@level1', [68, 26, -3], 22, {
        'C-stair-Stairs5@lowerLevel': 96.0,
        'C-stair-Stairs5@level2': 80.0,
        'C-corr-corridor3-p7@level1': 0.0,
    }),
    point('C-corr-corridor1-p0@level1', [66, 58, -3], 76, {
        'C-corr-corridor1-p1@level1': 4.0,
        'C-corr-corridor3-p0@level1': 2.8284271247461903,
    }),
    point('C-corr-corridor1-p1@level1', [70, 58, -3], 37, {
        'C-corr-corridor1-p0@level1': 4.0,
        'C-corr-corridor1-p2@level1': 5.0,
        'C-corr-corridor3-p0@level1': 2.8284271247461903,
        'C-classroom-C109@level1': 2.8284271247461903,
    }),
    point('C-corr-corridor1-p2@level1', [75, 58, -3], 127, {
        'C-corr-corridor1-p1@level1': 5.0,
        'C-corr-corridor1-p3@level1': 5.0,
        'C-classroom-C111@level1': 2.8284271247461903,
    }),
    point('C-corr-corridor1-p3@level1', [80, 58, -3], 334, {
        'C-corr-corridor1-p2@level1': 5.0,
        'C-corr-corridor1-p4@level1': 5.0,
        'C-classroom-C113@level1': 2.8284271247461903,
        'C-classroom-C114@level1': 10.198039027185569,
    }),
    point('C-corr-corridor1-p4@level1', [85, 58, -3], 332, {
        'C-corr-corridor1-p3@level1': 5.0,
        'C-corr-corridor1-p5@level1': 5.0,
        'C-classroom-C115@level1': 2.8284271247461903,
        'C-classroom-C116@level1': 10.04987562112089,
    }),
    point('C-corr-corridor1-p5@level1', [90, 58, -3], 191, {
        'C-corr-corridor1-p4@level1': 5.0,
        'C-corr-corridor1-p6@level1': 5.0,
        'C-classroom-C117@level1': 2.0,
    }),
    point('C-corr-corridor1-p6@level1', [95, 58, -3], 120, {
        'C-corr-corridor1-p5@level1': 5.0,
        'C-corr-corridor1-p7@level1': 5.0,
        'C-corr-corridor2-p0@level1': 2.8284271247461903,
    }),
    point('C-corr-corridor1-p7@level1', [100, 58, -3], 217, {
        'C-corr-corridor1-p6@level1': 5.0,
        'C-classroom-C119@level1': 2.0,
    }),
    point('C-corr-corridor2-p0@level1', [97, 60, -3], 226, {
        'C-corr-corridor2-p1@level1': 5.0,
        'C-corr-corridor1-p6@level1': 2.8284271247461903,
        'C-stair-Stairs4@level1': 1.0,
    }),
    point('C-corr-corridor2-p1@level1', [97, 55, -3], 49, {
        'C-corr-corridor2-p0@level1': 5.0,
        'C-corr-corridor2-p2@level1': 5.0,
    }),
    point('C-corr-corridor2-p2@level1', [97, 50, -3], 321, {
        'C-corr-corridor2-p1@level1': 5.0,
        'C-corr-corridor2-p3@level1': 5.0,
        'C-classroom-C129@level1': 3.605551275463989,
    }),
    point('C-corr-corridor2-p3@level1', [97, 45, -3], 289, {
        'C-corr-corridor2-p2@level1': 5.0,
        'C-corr-corridor2-p4@level1': 5.0,
    }),
    point('C-corr-corridor2-p4@level1', [97, 40, -3], 7, {
        'C-corr-corridor2-p3@level1': 5.0,
        'C-corr-corridor2-p5@level1': 5.0,
        'C-classroom-C131@level1': 3.0,
        'C-classroom-C134@level1': 7.0,
    }),
    point('C-corr-corridor2-p5@level1', [97, 35, -3], 329, {
        'C-corr-corridor2-p4@level1': 5.0,
        'C-corr-corridor2-p6@level1': 5.0,
    }),
    point('C-corr-corridor2-p6@level1', [97, 30, -3], 320, {
        'C-corr-corridor2-p5@level1': 5.0,
        'C-classroom-C133@level1': 3.605551275463989,
        'C-classroom-C135@level1': 6.708203932499369,
        'C-classroom-C138@level1': 9.219544457292887,
        'C-stair-Stairs2@level1': 4.123105625617661,
    }),
    point('C-corr-corridor3-p0@level1', [68, 60, -3], 53, {
        'C-corr-corridor3-p1@level1': 5.0,
        'C-corr-corridor1-p0@level1': 2.8284271247461903,
        'C-corr-corridor1-p1@level1': 2.8284271247461903,
        'C-classroom-PLAZA@level1': 8.246211251235321,
        'C-stair-Stairs3@level1': 0.0,
    }),
    point('C-corr-corridor3-p1@level1', [68, 55, -3], 164, {
        'C-corr-corridor3-p0@level1': 5.0,
        'C-corr-corridor3-p2@level1': 5.0,
    }),
    point('C-corr-corridor3-p2@level1', [68, 50, -3], 57, {
        'C-corr-corridor3-p1@level1': 5.0,
        'C-classroom-C112@level1': 9.219544457292887,
        'C-corr-clockLobby-p0@level1': 2,
    }),
    point('C-corr-corridor3-p3@level1', [68, 45, -3], 301, {
        'C-corr-corridor3-p4@level1': 5.0,
        'C-corr-clockLobby-p0@level1': 3,
    }),
    point('C-corr-corridor3-p4@level1', [68, 40, -3], 27, {
        'C-corr-corridor3-p3@level1': 5.0,
        'C-corr-corridor3-p5@level1': 5.0,
    }),
    point('C-corr-corridor3-p5@level1', [68, 35, -3], 323, {
        'C-corr-corridor3-p4@level1': 5.0,
        'C-corr-corridor3-p6@level1': 5.0,
    }),
    point('C-corr-corridor3-p6@level1', [68, 30, -3], 16, {
        'C-corr-corridor3-p5@level1': 5.0,
        'C-corr-corridor3-p7@level1': 4.0,
    }),
    point('C-corr-corridor3-p7@level1', [68, 26, -3], 324, {
        'C-corr-corridor3-p6@level1': 4.0,
        'C-classroom-LOWER SCHOOL LIBRATY@level1': 4.0,
        'C-stair-Stairs5@level1': 0.0,
        'C-classroom-SCHOOL CLINIC@level1': 2.0,
    }),

    # C | level2
    point('C-classroom-C209@level2', [66, 60, 2], 327, {
        'C-corr-corridor1-p0@level2': 2.0,
    }),
    point('C-classroom-C211@level2', [68, 60, 2], 221, {
        'C-corr-corridor3-p0@level2': 0.0,
    }),
    point('C-classroom-C213@level2', [72, 60, 2], 64, {
        'C-corr-corridor1-p1@level2': 2.8284271247461903,
    }),
    point('C-classroom-C215@level2', [77, 60, 2], 297, {
        'C-corr-corridor1-p2@level2': 2.8284271247461903,
    }),
    point('C-classroom-C218@level2', [77, 48, 2], 111, {
        'C-corr-corridor3-p2@level2': 9.219544457292887,
    }),
    point('C-classroom-C223,227@level2', [100, 60, 2], 158, {
        'C-corr-corridor1-p7@level2': 2.0,
    }),
    point('C-classroom-C229@level2', [100, 48, 2], 316, {
        'C-corr-corridor2-p2@level2': 3.605551275463989,
    }),
    point('C-classroom-C231@level2', [100, 40, 2], 55, {
        'C-corr-corridor2-p4@level2': 3.0,
    }),
    point('C-classroom-C234@level2', [90, 40, 2], 60, {
        'C-corr-corridor2-p4@level2': 7.0,
    }),
    point('C-classroom-C235@level2', [100, 26, 2], 262, {
        'C-corr-corridor2-p6@level2': 5.0,
    }),
    point('C-classroom-C238@level2', [90, 26, 2], 286, {
        'C-corr-corridor2-p6@level2': 8.06225774829855,
    }),
    point('C-classroom-C207@level2', [66, 48, 2], 58, {
        'C-corr-corridor3-p2@level2': 2.8284271247461903,
    }),
    point('C-classroom-C205@level2', [66, 42, 2], 193, {
        'C-corr-corridor3-p4@level2': 2.8284271247461903,
    }),
    point('C-classroom-C203@level2', [66, 34, 2], 263, {
        'C-corr-corridor3-p5@level2': 2.23606797749979,
    }),
    point('C-classroom-C201@level2', [66, 26, 2], 293, {
        'C-corr-corridor3-p6@level2': 4.47213595499958,
    }),
    point('C-classroom-C206@level2', [72, 42, 2], 8, {
        'C-corr-corridor3-p4@level2': 4.47213595499958,
    }),
    point('C-classroom-C204@level2', [72, 34, 2], 167, {
        'C-corr-corridor3-p5@level2': 4.123105625617661,
    }),
    point('C-classroom-C202@level2', [72, 26, 2], 196, {
        'C-corr-corridor3-p6@level2': 5.656854249492381,
    }),
    point('C-classroom-C219@level2', [85, 60, 2], 52, {
        'C-corr-corridor1-p4@level2': 2.0,
    }),
    point('C-classroom-C222@level2', [85, 48, 2], 47, {
        'C-corr-corridor1-p4@level2': 10.0,
    }),
    point('C-classroom-C221@level2', [90, 60, 2], 284, {
        'C-corr-corridor1-p5@level2': 2.0,
    }),
    point('C-stair-Stairs2@level2', [98, 26, 2], 34, {
        'C-stair-Stairs2@level1': 80.0,
        'C-stair-Stairs2@level3': 80.0,
        'C-corr-corridor2-p6@level2': 4.123105625617661,
    }),
    point('C-stair-Stairs3@level2', [68, 60, 2], 123, {
        'C-stair-Stairs3@level1': 80.0,
        'C-stair-Stairs3@level3': 80.0,
        'C-corr-corridor3-p0@level2': 0.0,
    }),
    point('C-stair-Stairs4@level2', [98, 60, 2], 67, {
        'C-stair-Stairs4@level1': 80.0,
        'C-stair-Stairs4@level3': 80.0,
        'C-corr-corridor2-p0@level2': 1.0,
    }),
    point('C-stair-Stairs5@level2', [68, 26, 2], 85, {
        'C-stair-Stairs5@level1': 80.0,
        'C-stair-Stairs5@level3': 80.0,
        'C-corr-corridor3-p6@level2': 4.0,
    }),
    point('C-corr-corridor1-p0@level2', [66, 58, 2], 275, {
        'C-corr-corridor1-p1@level2': 4.0,
        'C-corr-corridor3-p0@level2': 2.8284271247461903,
        'C-classroom-C209@level2': 2.0,
    }),
    point('C-corr-corridor1-p1@level2', [70, 58, 2], 81, {
        'C-corr-corridor1-p0@level2': 4.0,
        'C-corr-corridor1-p2@level2': 5.0,
        'C-corr-corridor3-p0@level2': 2.8284271247461903,
        'C-classroom-C213@level2': 2.8284271247461903,
    }),
    point('C-corr-corridor1-p2@level2', [75, 58, 2], 137, {
        'C-corr-corridor1-p1@level2': 5.0,
        'C-corr-corridor1-p3@level2': 5.0,
        'C-classroom-C215@level2': 2.8284271247461903,
    }),
    point('C-corr-corridor1-p3@level2', [80, 58, 2], 19, {
        'C-corr-corridor1-p2@level2': 5.0,
        'C-corr-corridor1-p4@level2': 5.0,
    }),
    point('C-corr-corridor1-p4@level2', [85, 58, 2], 264, {
        'C-corr-corridor1-p3@level2': 5.0,
        'C-corr-corridor1-p5@level2': 5.0,
        'C-classroom-C219@level2': 2.0,
        'C-classroom-C222@level2': 10.0,
    }),
    point('C-corr-corridor1-p5@level2', [90, 58, 2], 66, {
        'C-corr-corridor1-p4@level2': 5.0,
        'C-corr-corridor1-p6@level2': 5.0,
        'C-classroom-C221@level2': 2.0,
    }),
    point('C-corr-corridor1-p6@level2', [95, 58, 2], 82, {
        'C-corr-corridor1-p5@level2': 5.0,
        'C-corr-corridor1-p7@level2': 5.0,
        'C-corr-corridor2-p0@level2': 2.8284271247461903,
    }),
    point('C-corr-corridor1-p7@level2', [100, 58, 2], 148, {
        'C-corr-corridor1-p6@level2': 5.0,
        'C-classroom-C223,227@level2': 2.0,
    }),
    point('C-corr-corridor2-p0@level2', [97, 60, 2], 224, {
        'C-corr-corridor2-p1@level2': 5.0,
        'C-corr-corridor1-p6@level2': 2.8284271247461903,
        'C-stair-Stairs4@level2': 1.0,
    }),
    point('C-corr-corridor2-p1@level2', [97, 55, 2], 223, {
        'C-corr-corridor2-p0@level2': 5.0,
        'C-corr-corridor2-p2@level2': 5.0,
    }),
    point('C-corr-corridor2-p2@level2', [97, 50, 2], 186, {
        'C-corr-corridor2-p1@level2': 5.0,
        'C-corr-corridor2-p3@level2': 5.0,
        'C-classroom-C229@level2': 3.605551275463989,
    }),
    point('C-corr-corridor2-p3@level2', [97, 45, 2], 145, {
        'C-corr-corridor2-p2@level2': 5.0,
        'C-corr-corridor2-p4@level2': 5.0,
    }),
    point('C-corr-corridor2-p4@level2', [97, 40, 2], 179, {
        'C-corr-corridor2-p3@level2': 5.0,
        'C-corr-corridor2-p5@level2': 5.0,
        'C-classroom-C231@level2': 3.0,
        'C-classroom-C234@level2': 7.0,
    }),
    point('C-corr-corridor2-p5@level2', [97, 35, 2], 48, {
        'C-corr-corridor2-p4@level2': 5.0,
        'C-corr-corridor2-p6@level2': 5.0,
    }),
    point('C-corr-corridor2-p6@level2', [97, 30, 2], 330, {
        'C-corr-corridor2-p5@level2': 5.0,
        'C-classroom-C235@level2': 5.0,
        'C-classroom-C238@level2': 8.06225774829855,
        'C-stair-Stairs2@level2': 4.123105625617661,
    }),
    point('C-corr-corridor3-p0@level2', [68, 60, 2], 115, {
        'C-corr-corridor3-p1@level2': 5.0,
        'C-corr-corridor1-p0@level2': 2.8284271247461903,
        'C-corr-corridor1-p1@level2': 2.8284271247461903,
        'C-classroom-C211@level2': 0.0,
        'C-stair-Stairs3@level2': 0.0,
    }),
    point('C-corr-corridor3-p1@level2', [68, 55, 2], 118, {
        'C-corr-corridor3-p0@level2': 5.0,
        'C-corr-corridor3-p2@level2': 5.0,
    }),
    point('C-corr-corridor3-p2@level2', [68, 50, 2], 216, {
        'C-corr-corridor3-p1@level2': 5.0,
        'C-corr-corridor3-p3@level2': 5.0,
        'C-classroom-C218@level2': 9.219544457292887,
        'C-classroom-C207@level2': 2.8284271247461903,
    }),
    point('C-corr-corridor3-p3@level2', [68, 45, 2], 188, {
        'C-corr-corridor3-p2@level2': 5.0,
        'C-corr-corridor3-p4@level2': 5.0,
    }),
    point('C-corr-corridor3-p4@level2', [68, 40, 2], 96, {
        'C-corr-corridor3-p3@level2': 5.0,
        'C-corr-corridor3-p5@level2': 5.0,
        'C-classroom-C205@level2': 2.8284271247461903,
        'C-classroom-C206@level2': 4.47213595499958,
    }),
    point('C-corr-corridor3-p5@level2', [68, 35, 2], 128, {
        'C-corr-corridor3-p4@level2': 5.0,
        'C-corr-corridor3-p6@level2': 5.0,
        'C-classroom-C203@level2': 2.23606797749979,
        'C-classroom-C204@level2': 4.123105625617661,
    }),
    point('C-corr-corridor3-p6@level2', [68, 30, 2], 147, {
        'C-corr-corridor3-p5@level2': 5.0,
        'C-classroom-C201@level2': 4.47213595499958,
        'C-classroom-C202@level2': 5.656854249492381,
        'C-stair-Stairs5@level2': 4.0,
    }),

    # C | level3
    point('C-classroom-C311@level3', [70, 60, 7], 310, {
        'C-corr-mainCorridor-p1@level3': 5.0,
    }),
    point('C-classroom-C313@level3', [75, 60, 7], 103, {
        'C-corr-mainCorridor-p2@level3': 5.0,
    }),
    point('C-classroom-C315@level3', [85, 60, 7], 210, {
        'C-corr-mainCorridor-p4@level3': 5.0,
    }),
    point('C-classroom-C317@level3', [90, 60, 7], 69, {
        'C-corr-mainCorridor-p5@level3': 5.0,
    }),
    point('C-classroom-C319@level3', [100, 60, 7], 21, {
        'C-corr-corridor2-p0@level3': 3.0,
    }),
    point('C-classroom-C322@level3', [90, 42, 7], 135, {
        'C-corr-corridor2-p4@level3': 7.280109889280518,
    }),
    point('C-classroom-C324@level3', [90, 34, 7], 172, {
        'C-corr-corridor2-p5@level3': 7.0710678118654755,
    }),
    point('C-classroom-C326@level3', [90, 26, 7], 272, {
        'C-corr-corridor2-p6@level3': 8.06225774829855,
    }),
    point('C-classroom-C321@level3', [100, 48, 7], 94, {
        'C-corr-corridor2-p2@level3': 3.605551275463989,
    }),
    point('C-classroom-C323@level3', [100, 42, 7], 343, {
        'C-corr-corridor2-p4@level3': 3.605551275463989,
    }),
    point('C-classroom-C325@level3', [100, 34, 7], 198, {
        'C-corr-corridor2-p5@level3': 3.1622776601683795,
    }),
    point('C-classroom-C327@level3', [100, 26, 7], 149, {
        'C-corr-corridor2-p6@level3': 5.0,
    }),
    point('C-classroom-Lower School Gym@level3', [68, 26, 7], 290, {
        'C-corr-mainCorridor-p1@level3': 29.068883707497267,
    }),
    point('C-stair-Stairs2@level3', [98, 26, 7], 305, {
        'C-stair-Stairs2@level2': 80.0,
        'C-corr-corridor2-p6@level3': 4.123105625617661,
    }),
    point('C-stair-Stairs3@level3', [68, 60, 7], 340, {
        'C-stair-Stairs3@level2': 80.0,
        'C-corr-mainCorridor-p1@level3': 5.385164807134504,
    }),
    point('C-stair-Stairs4@level3', [98, 60, 7], 24, {
        'C-stair-Stairs4@level2': 80.0,
        'C-corr-corridor2-p0@level3': 1.0,
    }),
    point('C-stair-Stairs5@level3', [68, 26, 7], 171, {
        'C-stair-Stairs5@level2': 80.0,
        'C-corr-mainCorridor-p1@level3': 29.068883707497267,
    }),
    point('C-corr-mainCorridor-p0@level3', [65, 55, 7], 56, {
        'C-corr-mainCorridor-p1@level3': 5.0,
        'C-corr-connectToBuildingA-p0@level3': 8,
    }),
    point('C-corr-mainCorridor-p1@level3', [70, 55, 7], 233, {
        'C-corr-mainCorridor-p0@level3': 5.0,
        'C-corr-mainCorridor-p2@level3': 5.0,
        'C-classroom-C311@level3': 5.0,
        'C-classroom-Lower School Gym@level3': 29.068883707497267,
        'C-stair-Stairs3@level3': 5.385164807134504,
        'C-stair-Stairs5@level3': 29.068883707497267,
    }),
    point('C-corr-mainCorridor-p2@level3', [75, 55, 7], 319, {
        'C-corr-mainCorridor-p1@level3': 5.0,
        'C-corr-mainCorridor-p3@level3': 5.0,
        'C-classroom-C313@level3': 5.0,
    }),
    point('C-corr-mainCorridor-p3@level3', [80, 55, 7], 136, {
        'C-corr-mainCorridor-p2@level3': 5.0,
        'C-corr-mainCorridor-p4@level3': 5.0,
    }),
    point('C-corr-mainCorridor-p4@level3', [85, 55, 7], 29, {
        'C-corr-mainCorridor-p3@level3': 5.0,
        'C-corr-mainCorridor-p5@level3': 5.0,
        'C-classroom-C315@level3': 5.0,
    }),
    point('C-corr-mainCorridor-p5@level3', [90, 55, 7], 165, {
        'C-corr-mainCorridor-p4@level3': 5.0,
        'C-corr-mainCorridor-p6@level3': 5.0,
        'C-classroom-C317@level3': 5.0,
    }),
    point('C-corr-mainCorridor-p6@level3', [95, 55, 7], 265, {
        'C-corr-mainCorridor-p5@level3': 5.0,
        'C-corr-mainCorridor-p7@level3': 5.0,
        'C-corr-corridor2-p1@level3': 2.0,
    }),
    point('C-corr-mainCorridor-p7@level3', [100, 55, 7], 243, {
        'C-corr-mainCorridor-p6@level3': 5.0,
    }),
    point('C-corr-corridor2-p0@level3', [97, 60, 7], 32, {
        'C-corr-corridor2-p1@level3': 5.0,
        'C-classroom-C319@level3': 3.0,
        'C-stair-Stairs4@level3': 1.0,
    }),
    point('C-corr-corridor2-p1@level3', [97, 55, 7], 10, {
        'C-corr-corridor2-p0@level3': 5.0,
        'C-corr-corridor2-p2@level3': 5.0,
        'C-corr-mainCorridor-p6@level3': 2.0,
    }),
    point('C-corr-corridor2-p2@level3', [97, 50, 7], 86, {
        'C-corr-corridor2-p1@level3': 5.0,
        'C-corr-corridor2-p3@level3': 5.0,
        'C-classroom-C321@level3': 3.605551275463989,
    }),
    point('C-corr-corridor2-p3@level3', [97, 45, 7], 50, {
        'C-corr-corridor2-p2@level3': 5.0,
        'C-corr-corridor2-p4@level3': 5.0,
    }),
    point('C-corr-corridor2-p4@level3', [97, 40, 7], 107, {
        'C-corr-corridor2-p3@level3': 5.0,
        'C-corr-corridor2-p5@level3': 5.0,
        'C-classroom-C322@level3': 7.280109889280518,
        'C-classroom-C323@level3': 3.605551275463989,
    }),
    point('C-corr-corridor2-p5@level3', [97, 35, 7], 190, {
        'C-corr-corridor2-p4@level3': 5.0,
        'C-corr-corridor2-p6@level3': 5.0,
        'C-classroom-C324@level3': 7.0710678118654755,
        'C-classroom-C325@level3': 3.1622776601683795,
    }),
    point('C-corr-corridor2-p6@level3', [97, 30, 7], 311, {
        'C-corr-corridor2-p5@level3': 5.0,
        'C-classroom-C326@level3': 8.06225774829855,
        'C-classroom-C327@level3': 5.0,
        'C-stair-Stairs2@level3': 4.123105625617661,
    }),

    # Gate | level1
    point('Gate-classroom-Main Gate@level1', [-30, -30, -3], 95, {
        'A-classroom-ENTRANCE@level1': 55,
        'B-classroom-B ENTRANCE@level1': 52,
        'C-classroom-C ENTRANCE@level1': 69,
    }),

    # B | level1
    point('B-classroom-B ENTRANCE@level1', [22, -30, -3], 806, {
        'Gate-classroom-Main Gate@level1': 52,
        'A-classroom-ENTRANCE@level1': 59,
        'C-classroom-C ENTRANCE@level1': 50,
        'B-corr-corridor1-p4@level1': 20,
    }),

    # C | level1
    point('C-classroom-C ENTRANCE@level1', [65, 48, -3], 807, {
        'Gate-classroom-Main Gate@level1': 69,
        'B-classroom-B ENTRANCE@level1': 50,
        'C-corr-clockLobby-p0@level1': 3,
    }),
    point('C-corr-clockLobby-p0@level1', [68, 48, -3], 808, {
        'C-classroom-C ENTRANCE@level1': 3,
        'C-corr-corridor3-p2@level1': 2,
        'C-corr-corridor3-p3@level1': 3,
    }),

    # A | level1
    point('A-classroom-A PLAZA DOOR@level1', [40, 16, -3], 809, {
        'A-corr-mainCorridor-p4@level1': 4.5,
        'C-corr-plazaDoors-p0@level1': 15,
    }),

    # C | level1
    point('C-corr-plazaDoors-p0@level1', [65, 68, -3], 810, {
        'A-classroom-A PLAZA DOOR@level1': 15,
        'C-classroom-PLAZA@level1': 3,
    }),

    # A | level3
    point('A-corr-connectToBuildingC-p0@level3', [40, 25, 7], 811, {
        'A-corr-mainCorridor-p6@level3': 27,
        'C-corr-connectToBuildingA-p0@level3': 19,
    }),

    # C | level3
    point('C-corr-connectToBuildingA-p0@level3', [65, 63, 7], 812, {
        'A-corr-connectToBuildingC-p0@level3': 19,
        'C-corr-mainCorridor-p0@level3': 8,
    }),
]

GRAPH = {p["key"]: p for p in POINTS}
PLACES = sorted((p for p in POINTS if p["t"] == "classroom"),
                key=lambda p: p["f"] != "level1")

# 5. BROWSER INTERFACE ----------------------------------------------------
DOCUMENT = r"""<!doctype html>
<html lang="en">
<head>
<!--
  SCIS Hongqiao Campus Navigator | Single-file edition
  Open this file directly in a browser, or serve it as the GitHub Pages homepage.
  The fonts, icons, map and route planner are included in the file.
  To customize, search for these sections in your editor
    :root             Interface colors and layout
    const poi         Place names, icons and search terms
    HONGQIAO MAP DATA Rooms, coordinates and connections
    const Geo         Door positions and courtyard paths
    const cameras     Angles for the five entrance views
  Keep a backup before editing. Check changed routes on campus before sharing.
-->
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>SCIS Hongqiao Campus Navigator</title>
<meta name="description" content="Find classrooms, entrances and walking routes at SCIS Hongqiao Campus. Explore the campus in 3D and see directions floor by floor.">
<meta name="theme-color" content="#02255b">
<link rel="icon" href="data:image/svg+xml;base64,{{FAVICON}}" type="image/svg+xml">
<style>{{STYLES}}</style>







</head>
<body>
<header id="header"></header>
<main>
 <aside id="sheet">
  <button id="handle" data-action="expand"></button>
  <div id="panel"></div>
 </aside>
 <section id="map">
   <canvas id="model" tabindex="0"></canvas>
   <div id="markers"></div>
   <div id="toolbar"></div>
   <div id="maptools"></div>
   <div id="guidance"></div>
   <section id="atlas" hidden></section>
   <div id="popup" hidden></div>
 </section>
</main>
<dialog id="modal"></dialog>
<div id="toast" role="status" aria-live="polite"></div>
{{SCRIPTS}}
<template id="credits">SCIS map data from https://github.com/danielpikachu/SCIS-3D-Dynamic-Navigation

Copyright 2014 The DM Sans Project Authors (https://github.com/googlefonts/dm-fonts)

This Font Software is licensed under the SIL Open Font License, Version 1.1.
This license is copied below, and is also available with a FAQ at:
https://scripts.sil.org/OFL


-----------------------------------------------------------
SIL OPEN FONT LICENSE Version 1.1 - 26 February 2007
-----------------------------------------------------------

PREAMBLE
The goals of the Open Font License (OFL) are to stimulate worldwide
development of collaborative font projects, to support the font creation
efforts of academic and linguistic communities, and to provide a free and
open framework in which fonts may be shared and improved in partnership
with others.

The OFL allows the licensed fonts to be used, studied, modified and
redistributed freely as long as they are not sold by themselves. The
fonts, including any derivative works, can be bundled, embedded, 
redistributed and/or sold with any software provided that any reserved
names are not used by derivative works. The fonts and derivatives,
however, cannot be released under any other type of license. The
requirement for fonts to remain under this license does not apply
to any document created using the fonts or their derivatives.

DEFINITIONS
&quot;Font Software&quot; refers to the set of files released by the Copyright
Holder(s) under this license and clearly marked as such. This may
include source files, build scripts and documentation.

&quot;Reserved Font Name&quot; refers to any names specified as such after the
copyright statement(s).

&quot;Original Version&quot; refers to the collection of Font Software components as
distributed by the Copyright Holder(s).

&quot;Modified Version&quot; refers to any derivative made by adding to, deleting,
or substituting -- in part or in whole -- any of the components of the
Original Version, by changing formats or by porting the Font Software to a
new environment.

&quot;Author&quot; refers to any designer, engineer, programmer, technical
writer or other person who contributed to the Font Software.

PERMISSION &amp; CONDITIONS
Permission is hereby granted, free of charge, to any person obtaining
a copy of the Font Software, to use, study, copy, merge, embed, modify,
redistribute, and sell modified and unmodified copies of the Font
Software, subject to the following conditions:

1) Neither the Font Software nor any of its individual components,
in Original or Modified Versions, may be sold by itself.

2) Original or Modified Versions of the Font Software may be bundled,
redistributed and/or sold with any software, provided that each copy
contains the above copyright notice and this license. These can be
included either as stand-alone text files, human-readable headers or
in the appropriate machine-readable metadata fields within text or
binary files as long as those fields can be easily viewed by the user.

3) No Modified Version of the Font Software may use the Reserved Font
Name(s) unless explicit written permission is granted by the corresponding
Copyright Holder. This restriction only applies to the primary font name as
presented to the users.

4) The name(s) of the Copyright Holder(s) or the Author(s) of the Font
Software shall not be used to promote, endorse or advertise any
Modified Version, except to acknowledge the contribution(s) of the
Copyright Holder(s) and the Author(s) or with their explicit written
permission.

5) The Font Software, modified or unmodified, in part or in whole,
must be distributed entirely under this license, and must not be
distributed under any other license. The requirement for fonts to
remain under this license does not apply to any document created
using the Font Software.

TERMINATION
This license becomes null and void if any of the above conditions are
not met.

DISCLAIMER
THE FONT SOFTWARE IS PROVIDED &quot;AS IS&quot;, WITHOUT WARRANTY OF ANY KIND,
EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO ANY WARRANTIES OF
MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT
OF COPYRIGHT, PATENT, TRADEMARK, OR OTHER RIGHT. IN NO EVENT SHALL THE
COPYRIGHT HOLDER BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY,
INCLUDING ANY GENERAL, SPECIAL, INDIRECT, INCIDENTAL, OR CONSEQUENTIAL
DAMAGES, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING
FROM, OUT OF THE USE OR INABILITY TO USE THE FONT SOFTWARE OR FROM
OTHER DEALINGS IN THE FONT SOFTWARE.


ISC License

Copyright (c) 2026 Lucide Icons and Contributors

Permission to use, copy, modify, and/or distribute this software for any
purpose with or without fee is hereby granted, provided that the above
copyright notice and this permission notice appear in all copies.

THE SOFTWARE IS PROVIDED &quot;AS IS&quot; AND THE AUTHOR DISCLAIMS ALL WARRANTIES
WITH REGARD TO THIS SOFTWARE INCLUDING ALL IMPLIED WARRANTIES OF
MERCHANTABILITY AND FITNESS. IN NO EVENT SHALL THE AUTHOR BE LIABLE FOR
ANY SPECIAL, DIRECT, INDIRECT, OR CONSEQUENTIAL DAMAGES OR ANY DAMAGES
WHATSOEVER RESULTING FROM LOSS OF USE, DATA OR PROFITS, WHETHER IN AN
ACTION OF CONTRACT, NEGLIGENCE OR OTHER TORTIOUS ACTION, ARISING OUT OF
OR IN CONNECTION WITH THE USE OR PERFORMANCE OF THIS SOFTWARE.

---

The following Lucide icons are derived from the Feather project:

airplay, alert-circle, alert-octagon, alert-triangle, aperture, arrow-down-circle, arrow-down-left, arrow-down-right, arrow-down, arrow-left-circle, arrow-left, arrow-right-circle, arrow-right, arrow-up-circle, arrow-up-left, arrow-up-right, arrow-up, at-sign, calendar, cast, check, chevron-down, chevron-left, chevron-right, chevron-up, chevrons-down, chevrons-left, chevrons-right, chevrons-up, circle, clipboard, clock, code, columns, command, compass, corner-down-left, corner-down-right, corner-left-down, corner-left-up, corner-right-down, corner-right-up, corner-up-left, corner-up-right, crosshair, database, divide-circle, divide-square, dollar-sign, download, external-link, feather, frown, hash, headphones, help-circle, info, italic, key, layout, life-buoy, link-2, link, loader, lock, log-in, log-out, maximize, meh, minimize, minimize-2, minus-circle, minus-square, minus, monitor, moon, more-horizontal, more-vertical, move, music, navigation-2, navigation, octagon, pause-circle, percent, plus-circle, plus-square, plus, power, radio, rss, search, server, share, shopping-bag, sidebar, smartphone, smile, square, table-2, tablet, target, terminal, trash-2, trash, triangle, tv, type, upload, x-circle, x-octagon, x-square, x, zoom-in, zoom-out

The MIT License (MIT) (for the icons listed above)

Copyright (c) 2013-present Cole Bemis

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the &quot;Software&quot;), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED &quot;AS IS&quot;, WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
</template>
</body>
</html>
"""


MAP_PREAMBLE = r"""// HONGQIAO MAP DATA
// Each row gives the stable place key, building (b), floor (f), display name,
// type (t), original coordinates, routing order and links to adjacent places.
// Keep a key unchanged when renaming a place. A physical two-way connection
// requires a link in each direction.
"""


LOGO_SVG = r"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 50 48" fill="none" stroke-linejoin="round">
  <rect width="50" height="48" rx="9" fill="#02255b"/>
  <path d="M2 13v23c8-1 16 2 23 9 6-7 14-10 23-9V13" stroke="#aacefb" stroke-width="2.5"/>
  <path d="M6 8v24c7 0 14 3 19 8 5-5 12-8 19-8V8c-4 0-6 .6-9 2M6 8c4 0 6 .6 9 2" stroke="white" stroke-width="2.6"/>
  <path d="M25 30C22 26 14 18 14 12a11 11 0 1 1 22 0c0 6-8 14-11 18Z" fill="#fff"/>
  <circle cx="25" cy="12" r="5.6" fill="#02255b"/><circle cx="25" cy="12" r="3.6" fill="#ffd776"/>
</svg>
"""


STYLES = r"""@font-face{font-family:DM;src:url(assets/400Regular.woff) format('woff');font-weight:400;font-display:swap}
@font-face{font-family:DM;src:url(assets/700Bold.woff) format('woff');font-weight:600 900;font-display:swap}
:root{--navy:#02255b;--dark:#142642;--ink:#142642;--muted:#566980;--line:#e3eaf3;--bg:#f3f6fc;--lift:0 2px 5px #102a4e0b,0 4px 15px #102a4e08;--shade:0 8px 35px #102a4e20,0 2px 6px #102a4e09;--head:76px;--side:clamp(367px,29.5vw,430px);--gut:clamp(23px,2.1vw,34px);color-scheme:light}
*{box-sizing:border-box}
html,body{width:100%;height:100%;height:100dvh;overflow:hidden;margin:0}
body,button,input,select{font:400 1rem/1.4 DM,Arial,sans-serif;color:var(--ink);letter-spacing:-.012em}
body{background:#fff;-webkit-font-smoothing:antialiased}
button,input,select{padding:0;border:0;background:none;outline-offset:2px}
button,a,select{cursor:pointer;-webkit-tap-highlight-color:transparent;touch-action:manipulation}
button{display:inline-flex;align-items:center;justify-content:center;gap:9px;font-weight:600;transition:background-color .16s,color .16s,box-shadow .16s}
button:focus-visible,select:focus-visible,canvas:focus-visible{outline:3px solid #3783d2;outline-offset:-2px}
button:disabled{opacity:.52;cursor:default}
svg{width:1.25rem;height:1.25rem;flex:none;display:block;stroke-linecap:round;stroke-linejoin:round;stroke:currentColor;stroke-width:1.85;fill:none}
b,strong,h1,h2,h3{font-weight:700}
h1,h2,h3,p{margin:0}
h1{font-size:1.68rem;line-height:1.18;letter-spacing:-.045em}
h2{font-size:1.18rem;line-height:1.3;letter-spacing:-.032em}
h3{font-size:1rem}
p{line-height:1.5}
small,.small{font-size:.875rem;color:var(--muted);font-weight:400}
button.icon{width:40px;height:40px;border-radius:10px;flex:none;color:#566980}
.icon:hover,.lang:hover,.tool:hover,.choice:hover,.map-list button:hover{background:var(--bg);color:var(--navy)}
[hidden]{display:none!important}
#header,.row,.spread,.brand,nav,.lang,.mark,.place,.switchline,.group,.tags{display:flex;align-items:center}
.spread,#header{justify-content:space-between}
#header{background:#fff;height:var(--head);padding:0 var(--gut);border-bottom:1px solid var(--line);position:relative;z-index:11;gap:12px}
.brand{font-weight:700;letter-spacing:-.034em;gap:11px;white-space:nowrap;font-size:1.15rem}
.brand b{color:#02255b;font-size:1.55rem;letter-spacing:-.047em}
.brand img{width:37px;height:37px}
.brand i,.tools i{width:1px;height:23px;margin:0 4px;background:#d6dfeb}
nav{height:100%;gap:19px;position:absolute;left:50%;transform:translateX(-50%)}
nav button{height:100%;padding:0 12px;font-size:.955rem;position:relative;color:#566980;gap:9px}
nav button:hover,nav .on{color:var(--navy)}
nav .on:after{content:"";position:absolute;bottom:-1px;height:3px;background:var(--navy);left:4px;right:4px;border-radius:5px 5px 0 0}
.tools{gap:10px}
.lang{position:relative;padding:10px;gap:8px;font-size:.925rem;border-radius:9px}
.lang select,.picker select{appearance:none;opacity:0;position:absolute;inset:0;width:100%;height:100%}
.lang:focus-within,.picker:focus-within{outline:3px solid #3783d2}
.lang svg:last-child,.picker svg:last-child{width:16px;height:16px}
.tools .icon svg{width:22px;height:22px}
main{display:flex;height:calc(100% - var(--head));isolation:isolate;position:relative}
#sheet{width:var(--side);background:#fff;box-shadow:4px 0 15px #102a4e05;position:relative;z-index:5;flex:none;border-right:1px solid var(--line)}
#panel{padding:30px var(--gut) 24px;height:100%;overflow:auto;scrollbar-width:thin;scrollbar-color:#d6dfeb transparent;overscroll-behavior:contain}
#handle{display:none}
.title{margin:0 -6px 20px 0;gap:5px;min-height:35px}
.title .icon{width:35px;height:35px}
.title .icon svg{width:19px}
.entry{position:relative}
.fields{display:grid;gap:12px;position:relative}
.field{position:relative;background:#fff;border:1px solid #d6dfeb;border-radius:14px;height:75px;display:flex;align-items:center;gap:13px;padding-left:17px;padding-right:45px;transition:box-shadow .18s,border-color .18s}
.field:focus-within,.search:focus-within{box-shadow:0 0 0 3px #02255b13;border-color:#123d77}
.field>label{flex:1;min-width:0}
.field .small{font-weight:400;display:block;line-height:1.35;margin-bottom:2px}
.field input,.search input{display:block;font-weight:700;width:100%;outline:0;min-width:0;line-height:1.5;overflow:hidden;text-overflow:ellipsis}
input::placeholder{color:#6c83a1;opacity:1;font-weight:400}
.pin{width:21px;display:flex;justify-content:center;align-items:center;flex:none}
.pin.start:before{content:"";border-radius:50%;width:9px;height:9px;background:#02255b;border:3px solid white;box-shadow:0 0 0 2.5px #02255b}
.pin.end{color:#ea6147}
.pin.end svg{width:23px;height:23px;stroke-width:2.35}
.fields:after{content:"";position:absolute;left:27px;top:50px;height:62px;border-left:2px dotted #c3d1e2;pointer-events:none}
#swap{position:absolute;top:50%;right:15px;transform:translateY(-50%);box-shadow:var(--lift);background:#fff;border-radius:50%;border:1px solid #d6dfeb;width:39px;height:39px;color:var(--navy);z-index:2}
#swap:hover{background:#ebf2fc}
.field .erase{position:absolute;width:26px;height:26px;right:9px;top:9px;visibility:hidden}
.field:nth-child(2) .erase{top:auto;bottom:7px}
.field:hover .erase,.field:focus-within .erase{visibility:visible}
.erase svg{width:16px;height:16px}
.switchline{padding:20px 0;gap:10px;color:#142642;font-size:.931rem;justify-content:flex-start;width:100%;text-align:left;font-weight:400}
.switchline>svg{color:var(--muted);width:21px;height:21px}
.switchline>span:first-of-type{flex:1}
.switch{display:block;width:42px;border-radius:30px;padding:3px;background:#d6dfeb;transition:.18s;flex:none}
.switch:before{content:"";display:block;background:#fff;box-shadow:0 1px 3px #172a3638;border-radius:50%;width:18px;height:18px;transition:transform .18s}
[aria-checked=true] .switch{background:var(--navy)}
[aria-checked=true] .switch:before{transform:translateX(18px)}
.primary{border-radius:13px;background:var(--navy);color:white;min-height:52px;width:100%;padding:11px;font-size:1.04rem;letter-spacing:-.015em}
.primary:hover:not(:disabled){background:#123d77;box-shadow:0 3px 10px #02255b22}
.primary svg{width:21px;height:21px}
.sub{margin:26px 0 12px;border-top:1px solid var(--line);padding-top:24px}
.link{font-size:.885rem;color:var(--navy);min-height:32px;gap:4px;white-space:nowrap}
.link:hover{text-decoration:underline}
.link svg{width:15px}
.place{border-radius:11px;margin:0 -8px;padding:0 3px 0 8px;gap:2px}
.place:hover,.place.active{background:#ebf2fc}
.placebtn{flex:1;min-width:0;text-align:left;justify-content:flex-start;padding:11px 0;gap:14px;line-height:1.35}
.place strong,.place small,.step strong,.step small{display:block;overflow-wrap:anywhere}
.place strong,.step strong{font-size:.99rem;letter-spacing:-.018em}
.place small,.step small{font-size:.86rem;margin-top:3px;line-height:1.35}
.place .icon{color:#6c83a1;width:36px;height:36px}
.place .icon svg{width:19px}
.saved,.place .saved,.place .icon:hover{color:var(--navy)}
.saved svg{fill:#cadffc}
.mark{flex:none;justify-content:center;border-radius:12px;width:44px;height:44px;background:var(--wash,#e1ebfa);color:var(--dye,#02255b)}
.mark svg{width:22px;height:22px}
.results{background:#fff;border-radius:14px;border:1px solid #d6dfeb;box-shadow:var(--shade);position:absolute;z-index:7;margin-top:5px;left:-3px;right:-3px;padding:8px 13px;max-height:min(360px,44vh);overflow-y:auto;overscroll-behavior:contain;scrollbar-width:thin}
.results .placebtn{padding:9px 0;gap:11px}
.results .mark{width:35px;height:35px}
.results .mark svg{width:19px}
.results .small{padding:8px 0}
.search{display:flex;border:1px solid #d6dfeb;align-items:center;padding:12px;gap:11px;border-radius:12px;color:var(--muted)}
.search input{font-weight:400}
.filters{margin:12px 0 16px;gap:9px}
.picker{border:1px solid #d6dfeb;border-radius:11px;position:relative;font-size:.89rem;font-weight:600;min-height:41px;gap:6px;display:flex;align-items:center;justify-content:space-between;padding:7px 12px;cursor:pointer;flex:auto;line-height:1.2}
.caption{margin:20px 0 8px;gap:8px}
.empty{padding:32px 14px;text-align:center;color:var(--muted);line-height:1.6}
#map{isolation:isolate;flex:1;position:relative;overflow:hidden;background:radial-gradient(ellipse at 51% 45%,#ffffff4d,transparent 78%),radial-gradient(#80a1c130 .86px,transparent 1px) center/21px 21px,#eff4fa}
#model,#markers{position:absolute;inset:0;height:100%;width:100%;touch-action:none}
#model{cursor:grab}
#model:active{cursor:grabbing}
#markers{pointer-events:none;overflow:hidden}
#toolbar,#maptools,#guidance{position:absolute;display:flex;align-items:center;pointer-events:none}
#toolbar{top:24px;left:26px;right:26px;justify-content:space-between}
#toolbar>*,#maptools>*,#guidance>*{pointer-events:auto}
.control,.toggle,.tower,.maplabel,#popup{box-shadow:var(--lift);background:white;border:1px solid #d6dfeb;border-radius:13px}
.toggle{display:flex;align-items:center;gap:3px;padding:5px}
.toggle button{font-size:.94rem;gap:7px;height:37px;padding:0 14px;color:var(--muted);border-radius:9px}
.toggle .on{color:#fff;background:var(--navy)}
.toggle svg,.control svg{width:18px;height:18px}
.control{display:flex;gap:10px;justify-content:center;width:auto;min-height:48px;padding:10px 15px;font-size:.95rem;flex:none}
#maptools{right:25px;bottom:26px;flex-direction:column;gap:12px}
.tower{display:flex;flex-direction:column;align-items:center;overflow:hidden}
.tower hr{margin:0 10px;border:none;border-top:1px solid var(--line);width:60%}
.tool{height:46px;width:46px;color:#142642;border-radius:11px}
.tool svg{height:21px;width:21px}
#guidance{left:25px;bottom:25px;gap:12px;color:#566980;max-width:calc(100% - 100px)}
#guidance .note{font-size:.88rem;line-height:1.4;display:flex;align-items:center;gap:9px;pointer-events:none;flex-wrap:wrap}
#guidance svg{width:17px;height:17px}
.maplabel{position:absolute;pointer-events:auto;transform:translate(-50%,-100%);padding:8px 13px 8px 9px;gap:8px;font-size:.938rem;font-weight:700;line-height:1.2;white-space:nowrap;letter-spacing:-.028em;box-shadow:0 2px 5px #102a4e10,0 6px 16px #102a4e30;border:none;border-radius:10px}
.maplabel:after{content:"";width:11px;height:11px;transform:rotate(45deg);background:inherit;position:absolute;bottom:-5px;left:calc(50% - 5.5px);border-radius:0 0 3px}
.maplabel:hover{background:#f3f6fc;z-index:9;color:#123d77}
.maplabel .badge{font-size:.875rem;width:24px;height:24px;border-radius:7px;display:grid;place-items:center;background:var(--color);color:#fff}
.maplabel .badge svg{width:16px;height:16px}
.maplabel.endpoint{color:white;background:var(--color);z-index:4;padding:10px 13px;max-width:210px;white-space:normal}
.maplabel.endpoint svg{width:18px;height:18px}
.maplabel.mini{padding:5px 7px;font-size:.845rem;border-radius:7px}
.maplabel.mini:after{width:6px;height:6px;bottom:-3px;left:calc(50% - 3px)}
#popup{position:absolute;z-index:3;max-height:65%;overflow:auto;right:85px;bottom:25px;width:min(310px,calc(100% - 106px));padding:17px;box-shadow:var(--shade);overscroll-behavior:contain}
#popup .primary{margin-top:10px;min-height:41px;font-size:.95rem}
#popup .icon{width:28px;height:28px}
.detail{display:flex;gap:12px;align-items:center}
.detail>div:nth-child(2){flex:1}
.detail small{margin-top:3px;display:block}
#popup .small{display:block;margin-top:9px;line-height:1.4}
.choice{display:flex;align-items:center;justify-content:space-between;width:100%;padding:12px 0 8px;font-size:.94rem;gap:6px}
.choice span{flex:1;text-align:left}
.choice svg{width:17px}
#modal{width:min(470px,92vw);border-radius:21px;border:none;padding:26px;max-height:86dvh;color:var(--ink);box-shadow:0 20px 70px #132e3640}
#modal::backdrop{background:#102b3754;backdrop-filter:blur(3px)}
#modal p{font-size:.98rem;color:#566980;margin:7px 0 17px}
#modal h2{font-size:1.35rem}
#modal .switchline{padding:8px 0}
#modal h3{margin-top:17px}
#modal .primary{margin-top:10px;min-height:44px}
#modal a{color:var(--navy)}
#toast{position:fixed;bottom:28px;left:50%;transform:translate(-50%,15px);z-index:40;pointer-events:none;background:#142642;padding:12px 20px;color:white;border-radius:12px;opacity:0;box-shadow:var(--shade);transition:.2s;width:max-content;max-width:90vw;font-size:.94rem}
#toast.show{opacity:1;transform:translate(-50%,0)}
.itinerary{padding:17px;border-radius:15px;background:#ebf2fc;margin-bottom:15px}
.itinerary h2{margin:0 0 5px;line-height:1.4;overflow-wrap:anywhere}
.itinerary p{font-size:.905rem;color:#142642}
.itinerary .row{gap:6px;flex-wrap:wrap;margin-top:10px}
.tag{display:inline-flex;align-items:center;gap:5px;font-size:.84rem;padding:5px 8px;border-radius:7px;background:white;color:#02255b;font-weight:600}
.tag svg{width:16px;height:16px}
.alert{display:flex;align-items:flex-start;gap:8px;background:#fff4df;color:#814711;font-size:.92rem;padding:12px;border-radius:10px;margin:12px 0;line-height:1.45}
.step{position:relative;display:flex;width:100%;text-align:left;justify-content:flex-start;align-items:flex-start;gap:14px;padding:13px 7px;min-height:68px;border-radius:12px}
.step:hover,.step.on{background:#ebf2fc}
.step .mark{width:34px;height:34px;background:#e1ebfa;border-radius:50%;z-index:1}
.step .mark svg{width:17px;height:17px}
.step:last-child .mark{background:#ffebe6;color:#d94630}
.step:not(:last-child):before{content:"";position:absolute;left:23px;top:43px;height:calc(100% - 26px);border-left:2px dotted #c3d1e2}
.step strong{line-height:1.4}
.result-actions{gap:10px;margin-top:14px}
.result-actions button{flex:1;min-height:45px;font-size:.95rem}
.outline{border:1px solid #d6dfeb;border-radius:12px;color:var(--navy);padding:9px 12px}
.outline:hover{background:var(--bg)}
#guidance .outline{background:#fff;box-shadow:var(--lift)}
@media(max-width:1120px){nav{position:static;transform:none;gap:4px}.brand{font-size:1.06rem;gap:7px}.tools{gap:4px}#header{gap:8px}nav button{padding:0 9px;gap:6px}.brand b{font-size:1.3rem}.brand img{width:33px}.maplabel{font-size:.875rem;gap:6px;padding:7px 9px}.maplabel .badge{width:21px;height:21px}.maplabel.endpoint{padding:9px 11px}}
@media(min-width:831px) and (max-height:845px){:root{--head:66px}#panel{padding-top:22px}.sub{padding-top:17px;margin:21px 0 8px}.title{margin-bottom:16px}.field{height:66px}.fields:after{top:46px;height:51px}.placebtn{padding:9px 0}.switchline{padding:16px 0}.primary{min-height:48px}.mark{width:41px;height:41px}}
@media(max-width:960px){.brand span,.brand i{display:none}.tools i{display:none}#guidance .note{font-size:.81rem;gap:5px}.tools .icon{width:33px}}
@media(max-width:830px){
 :root{--head:60px;--gut:20px;--closed:min(350px,47dvh);--side:100%}
 #header{padding:0 15px}.brand{gap:6px}.brand b{font-size:1.27rem}.brand img{height:31px;width:31px}nav{gap:9px}nav button{min-width:44px;font-size:.83rem;gap:4px}nav button svg{width:18px}.tools .lang{padding:7px;font-size:.88rem}.tools .icon{height:36px}
 main{display:block}#map{height:calc(100% - var(--closed) + 18px);width:100%}
 #sheet{position:absolute;left:0;bottom:0;height:var(--closed);border-radius:22px 22px 0 0;box-shadow:0 -4px 21px #102a4e12;transition:height .25s ease;border:none}
 #sheet.open{height:94%}
 #sheet.compact{height:72px}
 main:has(.compact) #map{height:calc(100% - 54px)}
 #handle{display:flex;width:100%;height:24px;touch-action:none}
 #handle:after{content:"";height:5px;width:43px;background:#d6dfeb;border-radius:9px}
 #panel{height:calc(100% - 24px);padding:0 var(--gut) max(24px,env(safe-area-inset-bottom));scrollbar-width:none}
 .title{margin-bottom:11px;min-height:32px}
 h1{font-size:1.35rem}.field{height:58px;padding-left:15px;gap:12px;border-radius:12px}
 .field .small{font-size:.81rem;margin-bottom:0}.field input{font-size:1rem}
 .fields{gap:9px}.fields:after{left:25px;top:42px;height:42px}.field .erase{visibility:visible;right:7px;top:3px}.field:nth-child(2) .erase{bottom:3px}
 .switchline{padding:14px 0;font-size:.94rem}.primary{min-height:46px}
 .sub{margin-top:20px;padding-top:17px}.results{max-height:39dvh}
 #toolbar{top:12px;left:14px;right:14px}
 #maptools{bottom:31px;right:12px;gap:8px}.tool{width:39px;height:39px}.tool svg{width:18px;height:18px}
 .toggle{padding:3px;gap:2px;border-radius:11px}.toggle button{padding:0 10px;font-size:.87rem;height:32px;gap:5px}
 .control{min-height:40px;border-radius:11px;font-size:.9rem;padding:9px 11px}
 .toggle svg,.control svg{width:16px;height:16px}
 .maplabel{font-size:.815rem;border-radius:8px;padding:5px 7px;gap:5px}.maplabel .badge{font-size:.76rem;width:19px;height:19px;border-radius:5px}
 .maplabel.endpoint{padding:7px 9px;max-width:148px}.maplabel.endpoint svg{height:16px;width:16px}.maplabel:after{width:8px;height:8px;bottom:-3px;left:calc(50% - 4px)}
 #guidance{left:12px;bottom:30px}.note{display:none!important}#guidance .outline{font-size:.86rem;min-height:38px;padding:7px 10px}
 #popup{bottom:31px;left:10px;width:calc(100% - 72px);max-height:calc(100% - 88px);max-width:335px;padding:12px}
 .choice{padding:10px 0}
 .itinerary{padding:13px}
}
@media(max-width:610px){#header{padding:0 12px;gap:4px}nav{gap:2px}nav button{font-size:0;gap:0;padding:0 10px;min-width:40px}nav button svg{width:21px;height:21px}nav button.on:after{bottom:2px}.lang span{font-size:0}.lang{gap:2px}.lang svg:first-child{width:20px;height:20px}.tools{gap:2px}.brand{gap:5px}.brand b{font-size:1.17rem}.brand img{width:29px}.tools .lang{padding:8px 3px}.tools .icon svg{width:20px}.placebtn{padding:9px 0}#maptools .rotate{display:none}}
@media(max-height:670px) and (max-width:830px){:root{--closed:min(292px,53dvh);--head:52px}#handle{height:18px}.field{height:52px}.fields:after{height:39px;top:37px}.switchline{padding:10px 0}.primary{min-height:43px}.title{margin-bottom:8px}#panel{height:calc(100% - 18px)}.maplabel .badge{display:none}.maplabel.endpoint,.maplabel{font-size:.8rem;padding:6px}.maplabel.endpoint svg{display:none}#maptools .rotate{display:none}}
@media(prefers-reduced-motion:reduce){*{transition:none!important;scroll-behavior:auto!important}}
.maplabel{width:max-content}
.maplabel.transit{font-size:.86rem;pointer-events:none;color:#02255b;padding:7px 10px}
.maplabel.transit svg{width:16px;height:16px}
#guidance.walkthrough{max-width:calc(100% - 118px);z-index:2}
.walkbar{display:flex;align-items:center;gap:8px;padding:10px;background:white;box-shadow:var(--shade);border-radius:15px;max-width:100%}
.walkbar>div{min-width:150px;flex:1}
.walkbar strong{display:block;font-size:1rem;line-height:1.3;color:var(--ink);overflow-wrap:anywhere}
.walkbar small{font-size:.83rem;display:block}
.walkbar .icon{border:1px solid #d6dfeb;color:#123d77}
.walkbar .endwalk{border:none;color:#566980}
.walkbar .prev svg{transform:rotate(90deg)}
.walkbar .next svg{transform:rotate(-90deg)}
#steps{margin-top:5px}
#panel{scrollbar-width:none}
#panel::-webkit-scrollbar{display:none}
.result-actions button{font-size:.9rem;padding-inline:7px;gap:6px}
@media(min-width:831px) and (max-height:960px){.placebtn{padding-block:10px}}
@media(max-width:830px){
 :root{--closed:min(315px,47dvh)}
 #guidance.walkthrough{max-width:calc(100% - 70px)}
 .walkbar{gap:3px;padding:7px}
 .walkbar>div{min-width:0;padding:0 3px}
 .walkbar .icon{width:31px;height:35px}
 .walkbar strong{font-size:.89rem}
 .walkbar small{font-size:.8rem}
 .maplabel.endpoint{max-width:140px}
 #sheet.compact #panel{overflow:hidden}
 #sheet.open{height:100%}
}
@media(max-height:670px) and (max-width:830px){:root{--closed:min(280px,53dvh)}}
@media(max-width:375px){.title h1{font-size:1.2rem}#header{padding:0 7px}.brand{gap:3px}nav button{min-width:36px;padding:0 7px}.control{gap:5px;max-width:calc(100% - 135px)}.toggle button{padding:0 8px}#toolbar{gap:3px}.tools .lang{gap:0}}
/* The campus remains visible above the room-level plan. */
:lang(ko){word-break:keep-all;line-break:strict}
#map{--dock:clamp(298px,42%,530px);--gap:18px}
#map.split :is(#model,#markers){height:calc(100% - var(--dock) - var(--gap))}
#map.split #maptools{bottom:calc(var(--dock) + var(--gap) + 14px);right:18px;gap:6px}
#map.split .tool{width:40px;height:40px}
#map.split #guidance,#map.takeover :is(#toolbar,#model,#markers,#maptools){display:none}
#atlas{position:absolute;bottom:var(--gap);left:var(--gap);right:var(--gap);height:var(--dock);border-radius:21px;background:#fff;box-shadow:var(--shade);border:1px solid #d6dfeb;display:flex;align-items:stretch;padding:12px;gap:12px;isolation:isolate;overflow:hidden;z-index:2}
.floorInfo{display:flex;flex:0 0 clamp(198px,29%,315px);flex-direction:column;justify-content:center;padding:24px 0 2px 10px;min-width:0;gap:10px}
.floor-ref{display:flex;flex-direction:column;gap:4px}
.floor-ref span{color:#02255b;font-size:.78rem;letter-spacing:.034em;text-transform:uppercase;font-weight:700}
.floor-ref strong{font-size:1.31rem;line-height:1.22;letter-spacing:-.04em}
.floorTitle{display:flex;align-items:center;gap:6px;line-height:1.23;font-weight:700;overflow-wrap:anywhere;font-size:1.01rem}
.floorTitle svg{color:var(--navy);width:19px}
.floorTitle.dest,.floorTitle.dest svg{color:#c5402b}
.aux{font-size:.85rem;color:#566980;margin-top:-6px}
.atlas-controls{display:flex;position:absolute;left:14px;top:9px;gap:5px}
.atlas-controls .icon{background:#ebf2fc;width:34px;height:34px}
.atlas-controls .icon svg{width:18px}
.atlas-controls .icon:hover{background:#e1ebfa}
.planNote{font-size:.76rem;color:#566980;line-height:1.32}
.stoplist{display:flex;flex-wrap:wrap;align-items:center;gap:4px;max-height:88px;overflow:auto;scrollbar-width:thin;padding:2px 0}
.stoplist svg{width:12px;height:12px;color:#91a09f}
.stop{color:#142642;background:#ebf2fc;padding:7px 9px;font-size:.82rem;line-height:1.2;min-height:32px;white-space:nowrap;border-radius:9px}
.stop:hover{background:#e1ebfa}.stop.on{background:#02255b;color:white}
.drawing{flex:1;min-width:0;min-height:0;position:relative}
.drawing>svg{display:block;stroke:none;height:100%;width:100%;letter-spacing:-.01em}
.atlaspin{cursor:pointer;outline:none}
.atlaspin:hover rect,.atlaspin:focus rect{stroke:#123d77;stroke-width:2.2px}
.travel{display:flex;align-items:center;gap:5px}
.travel span{font-size:.82rem;flex:1;text-align:center;color:var(--muted);line-height:1.3}
.travel .icon{width:33px;height:36px;background:#ebf2fc;color:var(--navy)}
.travel .icon:last-child{background:var(--navy);color:white}
.travel .back svg{transform:rotate(180deg)}
#map.takeover #atlas{height:calc(100% - 2 * var(--gap))}
#atlas.gateonly{height:auto;right:80px;max-width:430px;min-height:140px}
#atlas.gateonly .floorInfo{flex-basis:100%;padding:5px}
#atlas.gateonly .atlas-controls{left:auto;right:10px}
#map:has(.gateonly:not([hidden])) #guidance{display:none}
#popup{z-index:9}
#atlas:not([hidden])~#popup{bottom:auto;top:50%;transform:translateY(-50%);right:27px}
.guide-start{min-height:39px;padding:8px;font-size:.92rem;margin-top:13px;border-radius:10px}
.guide-start svg{width:17px;height:17px}
.itinerary p{font-weight:700;color:#02255b}
.reopen{display:none}
.maplabel.transit{background:#6744ac;color:#fff;box-shadow:var(--lift);padding:6px 8px;gap:4px;font-size:.8rem}
.maplabel.transit:after{display:none}
.split .maplabel{font-size:.82rem;gap:5px;padding:6px 9px}
.split .maplabel .badge{font-size:.8rem;width:19px;height:19px}
@media (min-width:831px) and (max-height:775px){
  #map{--dock:clamp(230px,43%,300px);--gap:11px}
  .floorInfo{gap:7px;padding-top:31px}
  .floor-ref strong{font-size:1.14rem}
  .planNote{font-size:.71rem}
  .atlas-controls .icon{width:30px;height:30px}
  #map.split #toolbar{top:14px}
}
@media (min-width:831px) and (max-height:675px){.planNote{display:none}.floorInfo{gap:5px}.stop{padding:4px 6px;min-height:26px}#map.split .rotate{display:none}}
@media(max-width:830px),(min-width:831px) and (max-width:1020px){
 #map{--gap:10px;--dock:clamp(300px,51%,470px)}
 #atlas{flex-direction:column;gap:2px;padding:9px 6px 4px;border-radius:16px}
 .floorInfo{flex:0 0 auto;display:grid;grid-template-columns:minmax(0,1fr) auto;grid-template-rows:auto auto;align-items:center;padding:0 6px;gap:5px 10px}
 .floor-ref{flex-direction:row;align-items:center;gap:6px;grid-column:1/-1;padding-right:72px;flex-wrap:wrap}
 .floor-ref span{font-size:.72rem}.floor-ref strong{font-size:1.01rem}
 .floorTitle{font-size:.9rem;grid-row:2;min-width:0;line-height:1.15}
 .floorTitle svg{height:16px;width:16px}
 .stoplist{flex-wrap:nowrap;justify-content:flex-start;gap:2px;max-width:42vw;scrollbar-width:none}
 .stoplist svg{width:10px}.stop{min-height:29px;padding:6px;font-size:.77rem;border-radius:7px}
 .atlas-controls{left:auto;right:7px;top:6px;gap:4px}
 .atlas-controls .icon{width:31px;height:31px}
 .planNote,.aux{display:none}
 .travel span{display:none}
 .travel .icon{height:31px}
 #map.split .tool{height:35px;width:35px}
 #map.split #maptools{right:10px}
 #atlas.gateonly .floorInfo{min-height:104px;flex:1}
 #atlas.gateonly .travel span{display:block}
 #atlas.gateonly .travel{grid-row:3;grid-column:1/-1}
 #atlas.gateonly .floorTitle{grid-column:1/-1}
}
@media(max-width:830px){
 #map{--gap:7px;--dock:clamp(290px,50%,440px)}
 #atlas{bottom:19px}
 #map.split :is(#model,#markers){height:calc(100% - var(--dock) - 18px)}
 #map.split #maptools{bottom:calc(var(--dock) + 28px)}
 #sheet.compact .result-title .reopen{display:flex;margin-left:auto;font-size:.86rem;color:var(--navy);gap:4px;min-height:36px}
 #sheet.compact .result-title h1{font-size:1.14rem}
 .split .maplabel{font-size:.75rem;padding:5px 7px}
 .split .maplabel:not(.endpoint) span.badge+span{display:none}
 .split .maplabel .badge{display:grid;width:19px;height:19px}
 #map.takeover #atlas{height:calc(100% - 26px)}
 #map.takeover .planNote{display:block;grid-column:1/-1;font-size:.76rem}
 #atlas:not([hidden])~#popup{left:10px;width:calc(100% - 20px)}
 #map.split .rotate{display:none}
}
@media(max-width:830px) and (max-height:740px){
 #map{--dock:clamp(238px,52%,299px)}
 .split .maplabel{font-size:.72rem;padding:4px 6px}
 #map.split #maptools{gap:3px;bottom:calc(var(--dock) + 24px)}
 #map.split .tool{width:31px;height:31px}
 .floor-ref span{display:none}
 #map.split #toolbar{top:6px}
}
@media(max-height:580px){
 #map.split #atlas{height:calc(100% - 29px)}
 #map.split :is(#model,#markers,#maptools,#toolbar){display:none}
 .floorInfo{overflow:auto;justify-content:flex-start}
}
.maplabel.leader:after{display:none}
.maplabel.transit{display:inline-flex;align-items:center;gap:5px}
.compactStops{display:none}
#atlas .floorInfo{padding-top:36px;overflow-y:auto;scrollbar-width:thin}
#atlas .floorInfo::before,#atlas .floorInfo::after{content:"";margin-block:auto}
#atlas .floorInfo{justify-content:flex-start}
#atlas.gateonly .floorInfo{padding-top:6px}
@media(max-width:1020px){
 #atlas .floorInfo{padding-top:0;overflow-y:visible}
 #atlas .floorInfo::before,#atlas .floorInfo::after{display:none}
 .longStops{display:none}
 .compactStops{display:flex;align-items:center;gap:3px}
 .compactStops .picker{min-height:31px;padding:6px 7px;font-size:.77rem;gap:3px;background:#e1ebfa;border-color:#cadffc;color:#123d77;white-space:nowrap}
 .compactStops .picker svg{width:12px;height:12px}
 .compactStops .jump{width:28px;height:30px;border:1px solid var(--line);color:#02255b;border-radius:7px}
 .compactStops .jump svg{width:17px}
 .compactStops .back svg{transform:rotate(180deg)}
 .split .maplabel.transit{font-size:.72rem;padding:5px 6px}
}
@media (max-width:430px){
 .split .maplabel.transit svg{display:none}
 .floor-ref span{font-size:.66rem}
}
@media (min-width:831px) and (max-height:700px){
 #atlas .floorInfo::before,#atlas .floorInfo::after{display:none}
}
@media(max-height:580px){
 #map.split #atlas{height:calc(100% - 29px)}
}
/* Hongqiao */
#header{color:white;background:var(--navy);border:0;box-shadow:0 2px 9px #06295818}
#header button,#header button.brand b{color:inherit}
#header .brand img{width:43px;height:42px}
#header .brand b{font-size:1.86rem;line-height:1;letter-spacing:-.055em}
#header i{background:#ffffff42}
#header .brand i{height:33px;margin:0 5px}
#header .brand span{display:grid;gap:3px;text-align:left;line-height:1.12;font-size:1.05rem;letter-spacing:-.025em}
#header .brand small{color:#c6dcfa;font-size:.82rem;letter-spacing:.008em;font-weight:400}
#header nav button{color:#d2e1f5;font-weight:600}
#header nav .on,#header nav button:hover{color:white}
#header nav .on:after{background:#87bcff;height:3px;bottom:0}
#header .lang:hover,#header .icon:hover{background:#ffffff18;color:white}
#language option{color:var(--ink);background:#fff}
#header :focus-visible,#header .lang:focus-within{outline:2px solid #a2ccff}
.primary{box-shadow:0 3px 6px #14376310}
#find{box-shadow:0 4px 10px #163d731c}
#map{background:radial-gradient(ellipse at 50% 46%,#fff9,transparent 76%),radial-gradient(#7f9dbf38 .86px,transparent 1px) center/21px 21px,#eff4fa}
#guidance .entrances{display:flex;align-items:center;gap:8px;color:var(--navy);padding:11px 15px;white-space:nowrap}
#guidance .note{margin-left:5px}
#guidance .outline:hover{background:#f3f7ff}
#map.touring #guidance{position:absolute;bottom:20px;left:50%;transform:translateX(-50%);width:min(560px,calc(100% - 38px));max-width:none}
#map.touring :is(#toolbar,#markers,#maptools){display:none}
.tourcard{background:white;border-radius:18px;padding:15px 18px 17px;box-shadow:var(--shade);width:100%;border:1px solid var(--line)}
.tourcard strong{display:block;font-size:1.07rem;line-height:1.2;letter-spacing:-.025em;color:var(--ink);flex:1}
.tourcard .spread{gap:9px}
.tourcard em{display:block;font-size:.78rem;font-style:normal;color:#496381;font-weight:600;margin-bottom:3px;letter-spacing:.015em}
.tourcard .icon{width:34px;height:34px;color:var(--navy);background:#ebf2fc}
.tourcard .icon:hover{background:#dceafc}
.tourcard p{font-size:.94rem;color:#435773;margin-top:8px;line-height:1.36}
.tourcard .back svg{transform:rotate(180deg)}
.tourcard .icon:last-child{background:none;color:#53637a}
#map.touring{background:linear-gradient(#ddecfb,#f4f8fb 60%)}
#map.touring #model{cursor:default}
#map .via-pin{font-size:.815rem;line-height:1.2;font-weight:700;color:var(--navy);background:white;box-shadow:var(--lift);padding:6px 9px;gap:5px;border:1px solid #c7d7ed}
#map .via-pin svg{height:16px;width:16px}
#map .via-pin:after{display:none}
#map .via-pin:hover{background:#eef5ff}
#map .via-pin.passive{pointer-events:none}
#map .maplabel.endpoint{overflow-wrap:anywhere}
#map .maplabel.endpoint:hover{filter:brightness(1.1)}
#map .maplabel:focus-visible{outline:3px solid #5098e9}
#map .stop.on{background:#02255b}
#map .maplabel.mini{color:#19395e}
#map .clock-marker{background:#fff}
#map:has(#popup:not([hidden])) #guidance{visibility:hidden}
@media(max-width:1150px){#header .brand span{font-size:.94rem}#header .brand b{font-size:1.55rem}#header .brand img{width:36px;height:36px}#header .brand small{font-size:.78rem}#header nav{position:static;transform:none;gap:4px}}
@media(max-width:1000px){#header .brand i,#header .brand span>span,.note{display:none!important}#header .brand{display:grid;grid-template-columns:auto auto;column-gap:7px;row-gap:0;text-align:left}#header .brand img{grid-row:1/3}#header .brand span{align-self:start}#header .brand b{font-size:1.34rem;text-align:left}#header .brand small{font-size:.75rem}}
@media(max-width:750px){#header nav button{font-size:0;gap:0;padding:0 9px;min-width:40px}#header nav button svg{height:21px;width:21px}}
@media(max-width:610px){
 #header .brand img{width:31px;height:32px}#header .brand{column-gap:5px}
 #header .brand small{font-size:.72rem;letter-spacing:-.015em}
 #header .brand b{font-size:1.21rem}
 #map.touring #guidance{bottom:30px;width:calc(100% - 22px)}
 .tourcard{padding:12px;border-radius:15px}.tourcard p{font-size:.875rem}.tourcard .spread{gap:5px}.tourcard strong{font-size:.95rem}
 #map .via-pin{font-size:.75rem;padding:5px 6px}#map .via-pin svg{display:none}
 #map.split .maplabel.endpoint{max-width:119px}#map .maplabel.mini{font-size:.77rem}
 #map:not(.touring) #guidance .entrances{padding:7px 10px;font-size:.82rem}
}
@media(max-width:370px){#header nav button{min-width:32px;padding:0 5px}#header .brand img{width:25px}#header .brand small{font-size:.68rem}#header .brand b{font-size:1.12rem}#header .tools .icon{width:29px}#header .tools .lang{padding:6px 0}#header .tools .lang svg:nth-of-type(2){display:none}}
@media(max-height:550px){#map.touring .tourcard{padding:6px 10px}#map.touring .tourcard p{font-size:.81rem}#map.touring .tourcard em{display:none}#map.touring #guidance{bottom:22px}}
#map .via-pin{display:inline-flex;align-items:center;justify-content:center}
@media(max-width:830px){
  main:has(#map.touring) #sheet{transition:none}
}
"""


WORDS_JS = r"""const copyText = {
  previous:['Previous step','上一步','Étape précédente'],next:['Next step','下一步','Étape suivante'],
  nav:['Campus Navigator','校园导航','Plan du campus'],
  map:['Map','地图','Carte'],dir:['Directory','地点列表','Annuaire'],saved:['Saved','收藏','Favoris'],
  language:['Language','语言','Langue'],help:['Map guide','使用指南','Guide de la carte'],
  title:['Plan your route','路线规划','Planifier un trajet'],
  clear:['Reset route','重置路线','Réinitialiser'],start:['From','出发地','Départ'],end:['To','目的地','Arrivée'],
  findroom:['Search room or place','搜索教室或地点','Salle ou lieu'],reverse:['Swap locations','交换出发地和目的地','Inverser les lieux'],
  search:['Search all locations','搜索所有地点','Rechercher un lieu'],elevator:['Use elevator in Building B','在 B 楼使用电梯','Ascenseur du bâtiment B'],
  find:['Find route','查找路线','Trouver le trajet'],loading:['Finding route…','正在规划路线…','Calcul en cours…'],
  popular:['Popular places','常用地点','Lieux populaires'],all:['View all','查看全部','Tout voir'],
  save:['Save','收藏','Ajouter aux favoris'],remove:['Remove from saved','取消收藏','Retirer des favoris'],
  add:['Saved on this device','已在本设备收藏','Enregistré sur cet appareil'],removed:['Removed from saved','已取消收藏','Retiré des favoris'],
  allb:['All buildings','所有楼宇','Tous les bâtiments'],allf:['All floors','所有楼层','Tous les étages'],
  lowerLevel:['Lower level','地下一层','Niveau inférieur'],level:['Level {0}','{0} 楼','Niveau {0}'],bld:['Building {0}','{0} 楼','Bâtiment {0}'],
  labels:['Locations','地点','Lieux'],browse:['Browse directory','浏览地点列表','Accéder à l’annuaire'],
  nomatch:['No matches. Try a room number or building.','未找到地点，请试试教室编号或楼宇。','Aucun résultat. Essayez un numéro de salle ou un bâtiment.'],
  empty:['Tap the bookmark beside a location to save it here.','点击地点旁的书签即可在这里收藏该地点。','Utilisez le signet à côté d’un lieu pour le retrouver ici.'],
  savedHere:['On this device','保存在本机','Sur cet appareil'],floor:['Floor','楼层','Étage'],choices:['Choose a floor','选择楼层','Choisir un étage'],
  stairs:['Stairs','楼梯','Escaliers'],lift:['Elevator','电梯','Ascenseur'],
  gate:['Main Gate','学校正门','Portail principal'],plus:['Zoom in','放大','Agrandir'],minus:['Zoom out','缩小','Réduire'],
  rotate:['Rotate map','旋转地图','Faire pivoter la carte'],reset:['Reset view','重置视角','Recentrer'],
  motion:['Drag to rotate','拖动旋转','Glisser pour tourner'],pan:['Drag to pan','拖动平移','Glisser pour déplacer'],scroll:['Scroll to zoom','滚动缩放','Molette pour zoomer'],
  expand:['Expand panel','展开面板','Agrandir le panneau'],collapse:['Show map','显示地图','Afficher la carte'],
  directions:['Directions','路线指引','Itinéraire'],alt:['Route options','路线选项','Options du trajet'],
  avoid:['Avoid the A–C link on level 3','绕开三楼 A–C 连廊','Éviter la liaison A–C au niveau 3'],
  close:['Close','关闭','Fermer'],ok:['Done','完成','Terminé'],tryagain:['Try again','重试','Réessayer'],
  change:['Edit route','修改路线','Modifier'],new:['New route','新路线','Nouveau trajet'],back:['Back to map','返回地图','Retour à la carte'],
  step:['Route steps','路线步骤','Étapes'],units:['{0} route units','{0} 路线单位','{0} unités de trajet'],
  go:['Start at {0}','从{0}出发','Partir de {0}'],arrive:['Arrive at {0}','到达{0}','Arriver à {0}'],
  enter:['Continue to {0}','前往{0}','Continuer vers {0}'],pass:['Go past {0}','经过{0}','Passer par {0}'],
  link:['Cross to {0}','通过连廊前往{0}','Traverser vers {0}'],walk:['Follow the highlighted path','沿高亮路线前行','Suivre le chemin indiqué'],
  take:['Take {0} to {1}','乘坐{0}至{1}','Prendre {0} vers {1}'],climb:['Use {0} to reach {1}','走{0}前往{1}','Prendre {0} vers {1}'],
  nostair:['No stairs on map','地图路线无楼梯','Sans escalier sur le plan'],
  blocked:['The A–C link on level 3 is excluded from this route.','本路线已避开三楼 A–C 连廊。','La liaison A–C du niveau 3 est exclue du trajet.'],
  warning:['This route still uses stairs outside Building B.','此路线在 B 楼以外仍需走楼梯。','Cet itinéraire emprunte des escaliers hors du bâtiment B.'],
  different:['Choose two different places.','请选择两个不同的地点。','Choisissez deux lieux différents.'],
  missing:['Choose a location from the results.','请从搜索结果中选择地点。','Sélectionnez un lieu dans la liste.'],
  noRoute:['No route found for these locations.','未找到可用路线。','Aucun trajet trouvé pour ces lieux.'],
  error:['Could not reach the routing service. Try again.','暂时无法连接路线服务，请重试。','Service de navigation indisponible. Réessayez.'],
  placeFrom:['Start here','从这里出发','Départ ici'],placeTo:['Go here','到这里去','Arrivée ici'],
  clearField:['Clear field','清空','Effacer'],fitRoute:['Show full route','显示全程','Voir le trajet entier'],
  floorView:['Show floor','查看楼层','Voir l’étage'],highlight:['Select a step to see its floor.','选择步骤查看对应楼层。','Sélectionnez une étape pour voir son étage.'],
  usage:['Search for a room or a place. Pick a result for each field, then choose Find route. Select any step to focus on its floor.','搜索教室或地点，选好起点和终点后点击“查找路线”。选择路线步骤即可查看对应楼层。','Choisissez deux lieux, puis lancez le calcul du trajet. Sélectionnez une étape pour voir son étage.'],
  mapHelp:['Select a building to browse its floors. Drag the 3D view to rotate, or zoom in to pan. Switch to 2D for a top-down view. Floor dots mark rooms.','选择楼宇查看楼层。拖动三维地图旋转，放大后可平移。切换至二维俯视图，楼层上的圆点代表教室。','Choisissez un bâtiment pour parcourir ses étages. Faites pivoter la vue 3D ou zoomez pour la déplacer. En vue 2D, les points indiquent les salles.'],
  rule:['This replaces stairs with the elevator only in Building B. Routes in other buildings may still include stairs.','此选项仅在 B 楼内用电梯代替楼梯，其他楼宇可能仍需走楼梯。','Ce réglage remplace les escaliers par l’ascenseur dans le bâtiment B uniquement. Ailleurs, des escaliers restent possibles.'],
  data:['Map and routing','地图和路线','Carte et calcul'],
  visits:['Total visits','访问总数','Visites'],
  original:['Original SCIS navigation system','原版 SCIS 导航系统','Navigation SCIS d’origine'],
  unavail:['Live status unavailable. This route uses the saved map.','实时信息不可用，本路线使用已保存的地图。','État en direct indisponible. Trajet basé sur le plan enregistré.'],
  session:['Saved for this session','已在本次会话中收藏','Enregistré pour cette session']
}
const poi={
 'Main Gate':['Main Gate','学校正门','Portail principal','Landmark',0,'main entrance school'],
 'LOWER SCHOOL LIBRATY':['Lower School Library','小学图书馆','Bibliothèque du primaire','BookOpen',1,'library books ls'],
 'CAFETERIA':['Cafeteria','食堂','Cafétéria','Utensils',2,'lunch food cafeteria dining canteen cantine'],
 'THEATER':['Theater','剧场','Théâtre','Drama',3,'theatre auditorium performance'],
 'SCHOOL CLINIC':['School Clinic','校医室','Infirmerie','Cross',4,'nurse health medical'],
 'US Gym':['Upper School Gym','中学体育馆','Gymnase du secondaire','Dumbbell',0,'us gym sports pe'],
 'Lower School Gym':['Lower School Gym','小学体育馆','Gymnase du primaire','Dumbbell',0,'ls sports pe'],
 'WELCOMECENTER':['Welcome Center','接待中心','Accueil','Building2',1,'reception visitors center centre'],
 'ENTRANCE':['Entrance','入口','Entrée','DoorOpen',0,'lobby entrance'],
 'CAFE':['Café','咖啡厅','Café','Coffee',2,'food cafe coffee'],
 'PRACTICE':['Practice','练习室','Salle de répétition','Music',3,'practice music'],
 'PLAZA':['Plaza','广场','Place','Trees',0,'courtyard'],
 'C223,227':['C223 / C227','C223 / C227','C223 / C227','DoorClosed',1,'C223 C227']
}

// Keep the original POI keys stable so saved places and Python route IDs survive translation.
const korean = {
  previous:'이전 단계',next:'다음 단계',
  nav:'캠퍼스 길찾기',map:'지도',dir:'장소 목록',saved:'즐겨찾기',language:'언어',help:'지도 사용법',title:'길찾기',clear:'경로 초기화',
  start:'출발지',end:'도착지',findroom:'교실 번호 또는 장소 검색',reverse:'출발지와 도착지 바꾸기',search:'모든 장소 검색',
  elevator:'B동에서 엘리베이터 이용',find:'경로 찾기',loading:'경로를 찾는 중…',popular:'자주 찾는 장소',all:'전체 보기',save:'즐겨찾기에 추가',remove:'즐겨찾기에서 삭제',
  add:'이 기기에 저장했습니다',removed:'즐겨찾기에서 삭제했습니다',allb:'모든 건물',allf:'전체 층',lowerLevel:'지하층',level:'{0}층',bld:'{0}동',
  labels:'장소',browse:'장소 목록 보기',nomatch:'검색 결과가 없습니다. 교실 번호나 건물 이름을 입력해 보세요.',empty:'장소 옆의 책갈피를 누르면 여기에 저장됩니다.',
  savedHere:'이 기기에 저장됨',floor:'층',choices:'층을 선택하세요',stairs:'계단',lift:'엘리베이터',gate:'정문',plus:'확대',minus:'축소',rotate:'지도 회전',
  reset:'보기 초기화',motion:'드래그하여 회전',pan:'드래그하여 이동',scroll:'스크롤하여 확대 또는 축소',expand:'안내 펼치기',collapse:'지도 보기',
  directions:'경로 안내',alt:'경로 옵션',avoid:'A동과 C동 사이의 3층 연결 통로 피하기',
  close:'닫기',ok:'확인',tryagain:'다시 시도',change:'경로 수정',new:'새 경로',back:'지도로 돌아가기',step:'이동 순서',units:'경로 가중치 {0}',
  go:'{0}에서 출발',arrive:'{0} 도착',enter:'{0} 진입',pass:'{0} 지나가기',link:'연결 통로를 따라 {0}까지 이동',walk:'표시된 경로를 따라 이동하세요',
  take:'{0} 이용 · {1}까지 이동',climb:'{0} 이용 · {1}까지 이동',nostair:'계단 없는 경로',blocked:'A동과 C동 사이의 3층 연결 통로를 제외한 경로입니다.',
  warning:'B동 이외의 건물에서는 계단을 이용해야 합니다.',different:'출발지와 도착지를 다르게 선택하세요.',missing:'검색 결과에서 장소를 선택하세요.',
  noRoute:'두 장소 사이의 경로를 찾지 못했습니다.',error:'길찾기 서비스에 연결할 수 없습니다. 다시 시도해 주세요.',placeFrom:'여기에서 출발',placeTo:'도착지로 설정',
  clearField:'입력 지우기',fitRoute:'전체 경로',floorView:'층별 지도 보기',highlight:'단계를 선택하면 해당 층의 지도가 표시됩니다.',
  usage:'교실 번호나 장소를 검색해 출발지와 도착지를 선택한 다음 경로 찾기를 누르세요. 이동 순서에서 각 단계를 누르면 해당 층의 지도를 볼 수 있습니다.',
  mapHelp:'건물을 눌러 층별 지도를 확인하세요. 3D 지도는 드래그하여 회전하고 확대 후에는 이동할 수 있습니다. 위에서 보려면 2D를 선택하세요.',
  rule:'B동에서만 계단 대신 엘리베이터를 이용합니다. 다른 건물에서는 계단이 포함될 수 있습니다.',data:'지도 및 경로 정보',visits:'누적 방문 수',original:'기존 SCIS 길찾기',
  unavail:'실시간 정보를 불러올 수 없어 저장된 지도를 사용합니다.',session:'현재 세션에 저장했습니다'
}
for(const [id,label] of Object.entries(korean)) copyText[id][3]=label
const placesKo={
  'Main Gate':['정문','학교 입구'], 'LOWER SCHOOL LIBRATY':['초등 도서관','초등부 도서실'], 'CAFETERIA':['카페테리아','학생 식당 급식실 구내식당 점심'],
  'THEATER':['공연장','강당 극장 대강당'], 'SCHOOL CLINIC':['보건실','양호실 의무실 간호사'], 'US Gym':['중고등 체육관','중등부 고등부 체육관'],
  'Lower School Gym':['초등 체육관','초등부 체육관'], WELCOMECENTER:['웰컴 센터','방문자 안내실 안내 데스크'], ENTRANCE:['입구','현관 출입구'],
  CAFE:['카페','커피'], PRACTICE:['연습실','음악 연습실'], PLAZA:['광장','중정'], 'C223,227':['C223 / C227','C223 C227']
}
for(const [id,[label,aliases]] of Object.entries(placesKo)){poi[id][6]=label;poi[id][5]+=' '+aliases}
Object.assign(copyText,{
  field:['Sports field','运动场','Terrain de sport','운동장'],
  courtyard:['Courtyard','庭院','Cour','중정'],
  view360:['See the courtyard in 360°','查看校园全景','Voir la cour à 360°','중정 360° 사진 보기'],
  up:['Go up to {0}','上至{0}','Monter au {0}','{0}까지 올라가기'],
  down:['Go down to {0}','下至{0}','Descendre au {0}','{0}까지 내려가기'],
  wayTo:['Follow the hall to {0}','沿走廊前往{0}','Suivre le couloir vers {0}','복도를 따라 {0}까지 이동'],
  arriveBy:['Near {0}','靠近{0}','Près de {0}','{0} 근처'],
  rightTurn:['Turn right near {0}','在{0}附近右转','Tourner à droite près de {0}','{0} 부근에서 오른쪽으로 돌기'],
  leftTurn:['Turn left near {0}','在{0}附近左转','Tourner à gauche près de {0}','{0} 부근에서 왼쪽으로 돌기'],
  enterVia:['Enter {0} by {1}','从{1}附近进入{0}','Entrer dans le {0} près de {1}','{1} 쪽에서 {0} 진입'],
  floorPlan:['Floor plan','楼层平面图','Plan d’étage','층별 지도'],
  expandPlan:['Enlarge floor plan','放大楼层图','Agrandir le plan','층별 지도 확대'],
  shrinkPlan:['Show both maps','同时显示两张地图','Voir les deux cartes','두 지도 함께 보기'],
  hidePlan:['Hide floor plan','收起楼层图','Masquer le plan','층별 지도 접기'],
  startGuide:['Start walkthrough','逐步导航','Démarrer le guidage','단계별 안내 시작'],
  destFloor:['Destination floor','目的地楼层','Étage d’arrivée','도착 층'],
  fromFloor:['Starting floor','起点楼层','Étage de départ','출발 층'],
  midFloor:['On the way','途经楼层','En chemin','경유 층'],
  shortcut:['Level {0}','{0} 楼','Niveau {0}','{0}층'],
  planNote:['Room positions from the campus map. Symbols are not to scale.','教室位置来自校园地图，图标大小为示意。','Positions du plan du campus. Symboles hors échelle.','캠퍼스 지도에 표시된 위치입니다. 기호는 실제 크기와 다릅니다.'],
  notePlan:['Room markers use the original map coordinates. Lines connect labels to their positions. Some rooms and stairs share a point. Follow campus signs for the exact door.','标点来自原校园地图。引线连接标签与实际标点。部分楼梯和教室共用同一点，具体门口请以现场指示为准。','Les repères suivent le plan d’origine. Un trait relie chaque étiquette à son repère. Des salles et escaliers partagent un point. Vérifiez les portes sur place.','교실과 계단은 기존 지도의 좌표에 표시됩니다. 선은 이름표와 위치를 연결합니다. 일부 교실과 계단은 좌표가 같습니다. 정확한 출입문은 현장 표지판을 확인하세요.'],
  outside:['Follow the path across the courtyard','沿庭院小路前行','Traverser la cour','중정을 가로질러 이동'],
  legendStart:['Start','起点','Départ','출발'],legendEnd:['Destination','终点','Arrivée','도착'],
  point:['Location','地点','Lieu','위치'],via:['Via {0}','经{0}','Via {0}','{0} 경유'],
  gateHint:['Facing the clock tower, A is on your left and B on your right.','面向钟楼，左侧是 A 楼，右侧是 B 楼。','Face à la tour, A est à gauche et B à droite.','시계탑을 바라보면 왼쪽이 A동, 오른쪽이 B동입니다.'],
  selectFloor:['Choose a route floor','选择途经楼层','Choisir l’étage du trajet','경로에서 층 선택'],
  nextFloor:['Next floor on route','下一个楼层','Étage suivant','다음 경유 층'],prevFloor:['Previous floor on route','上一个楼层','Étage précédent','이전 경유 층'],
  entranceA:['A entrance','A 楼入口','Entrée A','A동 입구'],entranceB:['B entrance','B 楼入口','Entrée B','B동 입구'],
  floorCount:['{0} floor changes','换层 {0} 次','{0} changements de niveau','층간 이동 {0}회'],
  connection:['{0}–{1} walkway','{0}–{1} 连廊','Passerelle {0}–{1}','{0}동–{1}동 연결 통로']
})
Object.assign(copyText,{
  gateA:['With the clock tower ahead, look left for the flags at Building A.','面向钟楼，左侧挂有各国国旗的是 A 楼。','Face à la tour, repérez les drapeaux du bâtiment A sur votre gauche.','시계탑을 바라보고 왼쪽에 여러 나라의 국기가 걸린 A동을 찾으세요.'],
  nextLink:['Follow the hall to the {0}','沿走廊前往{0}','Suivre le couloir vers la {0}','복도를 따라 {0}까지 이동'],
  sameLevel:['On the same floor','同一楼层','Même étage','같은 층'],
  accessPoint:['At {0}','位于{0}','À {0}','{0} 위치'],
  showBoth:['Overview and floor','全景与楼层','Vue et étage','전체 지도와 층별 지도']
})

// Hongqiao approach points, entrances and courtyard landmarks.
Object.assign(poi,{
  'ENTRANCE':['A main entrance','A 楼正门','Entrée principale A','DoorOpen',0,'lobby entrance flags upper school 국기 A동 정문','A동 정문'],
  'B ENTRANCE':['B entrance','B 楼入口','Entrée B','DoorOpen',0,'glass canopy entrance 유리 지붕 B동 입구','B동 입구'],
  'C ENTRANCE':['C main entrance','C 楼正门','Entrée principale C','DoorOpen',0,'clock tower lower school entrance 钟楼 시계탑 C동 정문','C동 정문'],
  'A PLAZA DOOR':['A Plaza exit','A 楼广场侧门','Porte A côté Plaza','DoorOpen',0,'plaza side outdoor entrance 광장 출입구','A동 광장 쪽 출입구'],
  'PLAZA':['Plaza','广场','Plaza','Trees',0,'plaza courtyard outside 플라자 광장','플라자']
})
Object.assign(copyText,{
  campus:['Hongqiao Campus','虹桥校区','Campus de Hongqiao','홍차오 캠퍼스'],
  entrances:['Entrances','入口导览','Entrées','출입구'],
  underClock:['Climb the front steps to the glass doors beneath the clock.','走上正面台阶，从钟楼下方的玻璃门进入。','Montez les marches et passez les portes vitrées sous l’horloge.','정면 계단을 올라 시계탑 아래 유리문으로 들어가세요.'],
  toA:['Enter A between the flags','从两排国旗之间进入 A 楼','Entrer dans A entre les drapeaux','국기가 있는 A동 정문으로 들어가기'],
  toB:['Enter B by the glass canopy','从玻璃雨棚旁进入 B 楼','Entrer dans B près de l’auvent vitré','유리 지붕 옆 B동 입구로 들어가기'],
  toC:['Enter C under the clock tower','从钟楼下方的正门进入 C 楼','Entrer dans C sous l’horloge','시계탑 아래 C동 정문으로 들어가기'],
  exitA:['Go to the Plaza exit in A','前往 A 楼通往广场的侧门','Rejoindre la sortie de A côté Plaza','A동의 플라자 쪽 출입구로 이동'],
  exitC:['Go to the doors under the clock','前往钟楼下的正门','Rejoindre les portes sous l’horloge','시계탑 아래 출입문으로 이동'],
  toGate:['Cross the courtyard to the Main Gate','穿过庭院前往学校正门','Traverser la cour vers le portail','중정을 가로질러 정문으로 이동'],
  clockLeft:['Turn left inside the lobby','进入门厅后左转','Tourner à gauche dans le hall','로비에서 왼쪽으로 돌기'],
  clockRight:['Turn right inside the lobby','进入门厅后右转','Tourner à droite dans le hall','로비에서 오른쪽으로 돌기'],
  walkAC:['Walk outside from A to the Plaza doors of C','走出 A 楼，经室外步道从广场侧门进入 C 楼','Sortir de A et entrer dans C par la Plaza','A동에서 밖으로 나와 플라자 쪽 문으로 C동에 들어가기'],
  walkCA:['Leave Plaza and walk outside to A’s side door','从广场出门，经室外步道进入 A 楼侧门','Sortir de la Plaza et rejoindre la porte latérale de A par l’extérieur','플라자에서 밖으로 나와 A동 옆문으로 들어가기'],
  bridgeWalk:['Cross the level 3 bridge to {0}','经三楼连廊前往{0}','Prendre la passerelle du niveau 3 vers {0}','3층 연결 통로를 건너 {0}으로 이동'],
  bridgeHall:['Follow the hall to the A–C bridge','沿走廊前往 A–C 连廊','Suivre le couloir vers la passerelle A–C','복도를 따라 A동과 C동 사이의 연결 통로로 이동'],
  plazaHall:['Walk through Plaza to the outside doors','穿过广场走到室外门口','Traverser la Plaza vers la sortie','플라자를 지나 바깥쪽 출입구로 이동'],
  plazaTag:['Outdoor walk · 1F','室外步道 · 1 楼','Extérieur · Niv. 1','야외 통로 · 1층'],
  plazaShort:['Plaza doors','广场侧门','Porte Plaza','플라자 출입문'],
  clockTag:['Clock tower doors','钟楼正门','Entrée de l’horloge','시계탑 정문'],
  bridgeTag:['A–C bridge · 3F','A–C 连廊 · 3 楼','Passerelle A–C · Niv. 3','A–C 연결 통로 · 3층'],
  pathLevel:['No floor changes','无需换楼层','Sans changement d’étage','층 이동 없음'],
  across:['Via the courtyard','经庭院','Par la cour','중정 경유'],
  tourC:['C · Clock tower','C 楼 · 钟楼','C · Tour de l’horloge','C동 · 시계탑'],
  tourPlaza:['Plaza · Between A and C','广场 · A 楼与 C 楼之间','Plaza · Entre A et C','플라자 · A동과 C동 사이'],
  hintPlaza:['Walk outdoors between the doors on 1F. The two-story wing belongs to C. Only the 3F bridge connects indoors.','一楼两扇门之间是室外步道。广场的一、二楼属于 C 楼，室内连廊仅在三楼。','Au niveau 1, passez dehors entre les portes. Les deux premiers niveaux font partie de C. Seule la passerelle du niveau 3 relie les bâtiments à l’intérieur.','1층 두 출입문 사이는 야외입니다. 플라자 쪽 1층과 2층은 C동이며 실내 연결 통로는 3층에만 있습니다.'],
  tourA:['A · Main entrance','A 楼 · 正门','A · Entrée principale','A동 · 정문'],
  hintA:['Look for the wide steps and two rows of flags facing the courtyard. The doors are in the glass atrium.','面向庭院的宽台阶两侧有国旗，入口在玻璃中庭。','Repérez le grand escalier côté cour. Les portes du hall vitré se trouvent entre les drapeaux.','중정에서 국기가 양옆에 걸린 넓은 계단을 찾으세요. 유리로 된 중앙 홀에 출입문이 있습니다.'],
  tourSide:['A · Outdoor stairs','A 楼 · 室外楼梯','A · Escalier extérieur','A동 · 야외 계단'],
  hintSide:['The stairs rise from the left to the double doors. The landing continues to the glass stairwell up to 5F.','从左侧沿台阶上到双扇门，沿平台向右可到通往五楼的玻璃楼梯间。','Montez de gauche à droite vers la double porte. Le palier mène à la cage d’escalier vitrée qui dessert le niveau 5.','왼쪽 계단을 오르면 양쪽으로 열리는 문이 있습니다. 오른쪽 평평한 통로 끝에 5층까지 이어지는 유리 계단실이 있습니다.'],
  tourB:['B · Glass canopy','B 楼 · 玻璃雨棚','B · Auvent vitré','B동 · 유리 지붕'],
  hintB:['Walk to the right of the courtyard. The short glass canopy is beside Building B and stops before the gate.','沿庭院右侧走。玻璃雨棚只在 B 楼旁边，没有延伸至校门。','Prenez la droite de la cour. L’auvent vitré longe le bâtiment B et s’arrête avant le portail.','중정 오른쪽으로 가세요. 짧은 유리 지붕은 B동 옆에만 있고 정문까지 이어지지 않습니다.'],
  gateC:['Walk straight across the courtyard toward the clock tower.','直穿庭院，朝钟楼走。','Traversez la cour tout droit vers l’horloge.','중정을 가로질러 시계탑을 향해 직진하세요.'],
  gateB:['Head right across the courtyard to the short canopy beside B.','向右穿过庭院，前往 B 楼旁的玻璃雨棚。','Traversez la cour à droite vers l’auvent de B.','중정 오른쪽으로 가서 B동 옆의 짧은 유리 지붕을 찾으세요.']
})
Object.assign(copyText,{
  preview:['This uses the outdoor walk by Plaza on level 1 for trips between A and C. There is no crossing on level 2.','开启后，A 楼与 C 楼之间的路线将经过一楼广场旁的室外步道。二楼不相通。','Les trajets entre A et C passeront par le chemin extérieur de la Plaza au niveau 1. Il n’y a pas de passage au niveau 2.','A동과 C동 사이를 이동할 때 1층 플라자 옆 야외 통로를 이용합니다. 2층에는 연결 통로가 없습니다.'],
  aboutPreview:['Routes are calculated on this device. Use Route options to avoid the level 3 bridge when it is closed.','在本机计算路线。三楼连廊关闭时，可在路线选项中选择绕行。','Le calcul se fait sur cet appareil. Si la passerelle est fermée, vous pouvez l’éviter dans les options.','기기에서 경로를 계산합니다. 3층 연결 통로가 닫혀 있으면 경로 옵션에서 해당 통로를 제외하세요.'],
  note:['The Hongqiao buildings and outdoor paths are illustrations based on photos. Follow posted signs and staff guidance on campus.','虹桥校区的建筑与室外步道根据照片绘制，仅供参考。请以现场标识和教职员工的指引为准。','Le dessin du campus de Hongqiao s’inspire des photos. Suivez la signalétique et les consignes du personnel sur place.','홍차오 캠퍼스의 건물과 야외 길은 사진을 참고한 그림입니다. 현장 표지판과 교직원의 안내를 따라 주세요.']
})
"""


JOURNEY_JS = r"""/* Split the original graph path at changes of building and level. An intermediate
   landing is a floor to inspect, never an instruction to leave the stairs. */
const transit=q=>q?.t==='stair'||q?.t==='elevator'
const shaft=q=>t(q.t==='elevator'?'lift':'stairs')+' '+q.name.replace(/^(Stairs|Elevator)/,'')
const sameLevel=(a,b)=>!!a&&!!b&&a.b===b.b&&a.f===b.f
const floorIndex=f=>f==='lowerLevel'?0:Number(f.slice(5))
const shortLevel=f=>f==='lowerLevel'?(lang===3?'지하':lang===1?'地下':'LL'):floorIndex(f)+(lang===3?'층':lang===1?'楼':'F')
const shortPlace=q=>q.b==='Gate'?t('gate'):q.b+' · '+shortLevel(q.f)
const distance=(q,r)=>Math.hypot(r.xyz[0]-q.xyz[0],r.xyz[1]-q.xyz[1])
const nearRooms=(q,limit=8)=>rooms.filter(a=>a!==q&&sameLevel(a,q)&&distance(a,q)<=limit).sort((a,b)=>distance(a,q)-distance(b,q))
function asLegs(path){
  const legs=[]
  for(const q of path){
    if(!sameLevel(legs.at(-1)?.q,q))legs.push({q,points:[],index:legs.length})
    legs.at(-1).points.push(q)
  }
  return legs.map((leg,i)=>({...leg,first:leg.q,last:leg.points.at(-1),before:legs[i-1]?.points.at(-1),after:legs[i+1]?.q}))
}
function landingTitle(a,b){
  return t(floorIndex(a.f)<floorIndex(b.f)?'up':'down',floor(b.f))
}
// Only describe turns on long, straight corridor runs. Do not infer door
// orientation from the last line between the hallway and a classroom.
function cornerHints(leg){
  let p=leg.points.filter((v,i,a)=>!i||distance(v,a[i-1])>.1),turns=[]
  for(let i=1;i<p.length-1;i++){
    const q=p[i]
    if(q.t!=='corridor'||q.name.startsWith('connect'))continue
    let j=i-1,k=i+1
    while(j>0&&distance(q,p[j])<7)j--
    while(k<p.length-1&&distance(q,p[k])<7)k++
    if(distance(q,p[j])<7||distance(q,p[k])<7||p[k].t!=='corridor'||p[j].t!=='corridor')continue
    const [x,y]=q.xyz,ax=x-p[j].xyz[0],ay=y-p[j].xyz[1],bx=p[k].xyz[0]-x,by=p[k].xyz[1]-y
    const dot=(ax*bx+ay*by)/distance(q,p[j])/distance(q,p[k])
    const ref=nearRooms(q,6.2)[0]
    if(!ref||Math.abs(dot)>.28||[leg.first,leg.last].includes(ref))continue
    if(turns.length&&distance(turns.at(-1).q,q)<12)continue
    turns.push({q,left:ax*by-ay*bx>0,title:t(ax*by-ay*bx>0?'leftTurn':'rightTurn',text(ref))})
  }
  return turns
}
const isBridge=q=>q?.name.startsWith('connectToBuilding')
const isPlazaDoor=q=>['A PLAZA DOOR','plazaDoors-p0'].includes(q?.name)
const isThreshold=q=>isBridge(q)||isPlazaDoor(q)||['C ENTRANCE','B ENTRANCE','ENTRANCE'].includes(q?.name)
const viaLabel=q=>isBridge(q)?t('bridgeTag'):isPlazaDoor(q)?t('plazaTag'):q.name==='C ENTRANCE'?t('clockTag'):text(q)
function crossing(a,b){
  if(isBridge(a))return t('bridgeWalk',building(b.b))
  if(isPlazaDoor(a))return t(b.b==='C'?'walkAC':'walkCA')
  if(b.b==='Gate')return t('toGate')
  return t('to'+b.b)
}
function buildSteps(route){
  const out=[],legs=route.legs
  function add(i,q,key,title,sub=subtitle(q)){
    out.push({leg:i,q,key,title,sub})
  }
  const start=route.path[0],lastStop=route.path.at(-1)
  add(0,start,'CircleDot',t('go',text(start)),start.b==='Gate'?t('gate'+legs[0].after.b):subtitle(start))
  for(const leg of legs){
    const {index:i,first:q,last,before,after,points}=leg
    if(before&&q.b!==before.b){
      let desc=isBridge(q)?t('bridgeTag'):isPlazaDoor(q)?t('plazaTag'):q.b==='Gate'?t('courtyard'):subtitle(q)
      if(q.b==='C'&&q.name==='C ENTRANCE')desc=t('underClock')
      add(i,q,isPlazaDoor(q)?'Footprints':isBridge(q)?'Signpost':q.b==='Gate'?'Landmark':'DoorOpen',crossing(before,q),desc)
    }
    if(q.b==='Gate')continue
    if(before&&before.b===q.b&&transit(q)){
      const intermediate=i>1&&legs[i-1].points.length===1&&legs[i-2].q.b===q.b&&legs[i-2].last.name===q.name
      if(!intermediate){
        let dest=i
        while(legs[dest].points.length===1&&legs[dest+1]?.q.b===q.b&&legs[dest+1].q.name===q.name)dest++
        const end=legs[dest].first
        add(dest,end,q.t==='elevator'?'Lift':'Stairs',landingTitle(before,end)+' · '+shaft(q),building(q.b)+' · '+floor(before.f)+' → '+floor(end.f))
        if(dest!==i)continue
      }else if(points.length===1)continue
    }
    const throughClock=q.name==='C ENTRANCE'&&points.length>2
    if(throughClock){
      const left=points[2].xyz[1]>48
      add(i,points[1],left?'CornerUpLeft':'CornerDownRight',t(left?'clockLeft':'clockRight'),subtitle(points[1]))
    }
    const turns=cornerHints(leg).filter(h=>h.q.name!=='clockLobby-p0'&&!isThreshold(h.q))
    for(const hint of turns)add(i,hint.q,hint.left?'CornerUpLeft':'CornerDownRight',hint.title)
    if(after&&q.b!==after.b&&points.length>1){
      const dest=isBridge(last)?t('bridgeHall'):last.name==='plazaDoors-p0'?t('plazaHall'):last.name==='A PLAZA DOOR'?t('exitA'):last.name==='C ENTRANCE'?t('exitC'):t('wayTo',text(last))
      add(i,last,'Footprints',dest)
    }else if(after&&transit(last)&&distance(q,last)>3)
      add(i,last,'Footprints',t('wayTo',shaft(last)))
    else if(!after&&distance(q,last)>7&&!turns.length)
      add(i,points[Math.floor(points.length/2)],'Footprints',t('wayTo',text(last)))
  }
  const near=nearRooms(lastStop,8).find(q=>!isThreshold(q))
  add(legs.length-1,lastStop,'MapPin',t('arrive',text(lastStop)),subtitle(lastStop)+(near?' · '+t('arriveBy',text(near)):''))
  return out
}

// Coordinates in the existing room directory use a quarter turn relative to
// the gate view. Door anchors are shared by the model and the outdoor routes.
const Geo=(()=>{
  const blocks={A:[-73,-32,-33,18],B:[27,66,-33,15],C:[-26,26,24,60],Gate:[-8,8,-52,-47]}
  const plaza=[-27,-11,14,26], span=[[-32,16],[-13,21]]
  const local=(b,x,y)=>b==='A'?[-33-(y-18)*.668,-6+(x-22)*1.06]:
    b==='B'?[27-(y+30)*.78,-6+(x-22)*1.06]:b==='C'?[(48-y)*1.04,24+(x-65)*.8]:[0,-49]
  function pos(q){
    switch(q.name){
      case 'ENTRANCE':return [-31,-6]
      case 'B ENTRANCE':return [24.8,-6]
      case 'A PLAZA DOOR':return [-31.8,10]
      case 'C ENTRANCE':return [0,20]
      case 'PLAZA':return [-21,19.7]
      case 'plazaDoors-p0':return [-22,14]
      case 'connectToBuildingC-p0':return span[0]
      case 'connectToBuildingA-p0':return span[1]
    }
    return local(q.b,...q.xyz)
  }
  const inside=(b,q)=>q.b===b
  // Inside each building the drawing follows the floor map. Between buildings
  // the same bends are used for both the paved walk and the highlighted trail.
  const outside={
    AG:[[-24,-6],[-24,-19],[-7,-39],[0,-42]],
    BG:[[22,-6],[22,-19],[7,-39],[0,-42]],
    CG:[[0,15],[0,-6],[0,-42]],
    AB:[[-24,-6],[0,-6],[22,-6]],
    BC:[[22,-6],[22,10],[14,12],[0,12],[0,16]],
    AC:[[-29,10],[-26,10],[-22,10]]
  }
  function bends(a,b){
    if(a.b===b.b||a.f!=='level1')return []
    const id=a.b[0]+b.b[0]
    return outside[id]||[...(outside[id[1]+id[0]]||[])].reverse()
  }
  const corridors=(list)=>{
    const groups={}
    for(const q of list.filter(q=>q.t==='corridor')){
      const id=q.b+'_'+q.f+'_'+q.name.replace(/-p\d+$/,'')
      ;(groups[id]??=[]).push(q)
    }
    let lanes=Object.values(groups)
    const lane=(...names)=>{
      const row=names.map(name=>list.find(q=>q.name===name))
      if(row.every(Boolean))lanes.push(row)
    }
    if(list.some(q=>q.b==='C')){
      lane('C ENTRANCE','clockLobby-p0')
      lane('plazaDoors-p0','PLAZA','corridor3-p0')
      lane('connectToBuildingA-p0','mainCorridor-p0')
    }
    if(list.some(q=>q.b==='A')){
      lane('ENTRANCE','mainCorridor-p0')
      lane('mainCorridor-p4','A PLAZA DOOR')
      lane('mainCorridor-p6','connectToBuildingC-p0')
    }
    if(list.some(q=>q.b==='B'))lane('B ENTRANCE','corridor1-p4')
    return lanes
  }
  return {blocks,local,pos,inside,corridors,bends,outside,span,plaza}
})()
"""


ATLAS_JS = r"""/* The detail panel is vector-based. Anchors stay at original room coordinates,
   even when text must be offset because of a nearby label or duplicate point. */
const Atlas=(()=>{
  const box=document.getElementById('atlas'),map=document.getElementById('map')
  let active
  const svg=(tag,attr,inner='')=>'<'+tag+' '+attr+'>'+inner+'</'+tag+'>'
  const ln=(a,b,color,w)=>svg('path','d="M'+a.join(' ')+' L'+b.join(' ')+'" stroke="'+color+'" stroke-width="'+w+'"')
  const circ=(a,r,c,edge='none',lw=1.4)=>svg('circle','cx="'+a[0]+'" cy="'+a[1]+'" r="'+r+'" fill="'+c+'" stroke="'+edge+'" stroke-width="'+lw+'"')
  const rect=(x,y,w,h,c,b,r=6)=>svg('rect','x="'+x+'" y="'+y+'" width="'+w+'" height="'+h+'" rx="'+r+'" fill="'+c+'" stroke="'+b+'"')
  const poly=(ps,c,w)=>svg('polyline','points="'+ps.map(p=>p.join(',')).join(' ')+'" fill="none" stroke="'+c+'" stroke-width="'+w+'" stroke-linecap="round" stroke-linejoin="round"')
  const describe=q=>transit(q)?shaft(q):q.t==='corridor'?viaLabel(q):text(q)
  const fitText=document.createElement('canvas').getContext('2d')
  function routePoints(leg,b){
    if(!leg)return []
    return leg.points.filter(q=>Geo.inside(b,q))
  }
  function plot(){
    const el=box.querySelector('.drawing')
    if(!el||!active||!el.clientHeight||!el.clientWidth)return
    const {b,f,leg,focus}=active
    const all=nodes.filter(q=>q.b===b&&q.f===f&&Geo.inside(b,q))
    const pins=all.filter(q=>q.t!=='corridor'||isBridge(q)||q.name==='plazaDoors-p0')
    if(!pins.length){el.innerHTML='';return}
    const small=el.clientWidth<470, crowded=pins.length>13,expanded=ui.fullPlan
    const W=Math.max(350,el.clientWidth),H=Math.max(crowded?244:180,el.clientHeight)
    const fs=expanded&&!small?15:small?(crowded?11.5:12.5):Math.min(15,Math.max(12,Math.min(W/40,H/19)))
    const h=Math.round(fs+10)
    fitText.font='700 '+fs+'px DM, Arial, sans-serif'
    const xvals=all.map(q=>q.xyz[0]),yvals=all.map(q=>q.xyz[1])
    const minX=Math.min(...xvals),maxX=Math.max(...xvals),minY=Math.min(...yvals),maxY=Math.max(...yvals)
    // The same gate-facing orientation as the unrotated campus view.
    const px=Math.min(W*.20, Math.max(48,W*.115)),py=Math.max(30,H*.135)
    const sx=(W-2*px)/Math.max(1,maxY-minY),sy=(H-2*py)/Math.max(1,maxX-minX)
    const anchor=q=>[W/2+((maxY+minY)/2-q.xyz[1])*sx,H/2+((maxX+minX)/2-q.xyz[0])*sy]
    const route=routePoints(leg,b)
    const walks=Geo.corridors(all).map(seq=>seq.map(anchor))
    const line=route.map(anchor).filter((p,i,a)=>!i||Math.hypot(p[0]-a[i-1][0],p[1]-a[i-1][1])>.5)
    let bg='',strokes='',labels='',dots='',arrows=''
    const c={A:'#ebf2fc',B:'#e8effb',C:'#f6eddf'}[b]
    bg+=rect(10,8,W-20,H-16,c,'#c3d1e2',15)
    for(const row of walks)if(row.length>1)bg+=poly(row,'#c3d1e2',13)
    for(const row of walks)if(row.length>1)bg+=poly(row,'#ffffff',11)
    const occupied=[],pinSpots=pins.map(anchor)
    const used=q=>leg?.points.includes(q)
    const priority=q=>q===ui.to?0:q===ui.from?1:used(q)||q===focus?2:transit(q)?3:4
    const arranged=pins.slice().sort((q,r)=>priority(q)-priority(r)||q.i-r.i)
    // Place each label near the actual point without covering a previous one,
    // the path, or a different room's anchor. Draw a leader back to its dot.
    const segs=[]
    for(let i=1;i<line.length;i++){
      const [x,y]=line[i-1],dx=line[i][0]-x,dy=line[i][1]-y,L=Math.hypot(dx,dy)
      for(let j=0;j<=L;j+=6)segs.push([x+j*dx/L,y+j*dy/L])
      if(L>30){
        for(let j=L/2%76||L/2;j<L-9;j+=76)if(j>10){
          arrows+=svg('path','d="M-3 -3 L1 0 L-3 3" transform="translate('+(x+dx*j/L)+' '+(y+dy*j/L)+') rotate('+(Math.atan2(dy,dx)*180/Math.PI)+')" stroke="white" stroke-width="2" fill="none" stroke-linecap="round"')
        }
      }
    }
    for(const q of arranged){
      const [x,y]=anchor(q),shaftPin=transit(q)
      const main=q===ui.to, start=q===ui.from, high=used(q)||q===focus
      let name=shaftPin?q.name.replace(/^(Stairs|Elevator)/,''):q.name==='plazaDoors-p0'?t('plazaShort'):q.name==='C ENTRANCE'?t('clockTag'):describe(q)
      let width=Math.min(W*.46,Math.max(35,Math.ceil(fitText.measureText(name).width)+(shaftPin?30:13)))
      const rx=width/2, ry=h/2
      const clip=(n,a,b)=>Math.max(a,Math.min(b,n))
      let bx,by,score=Infinity
      function consider(X,Y){
        X=clip(X,rx+3,W-rx-3);Y=clip(Y,ry+3,H-ry-3)
        let cost=Math.hypot(X-x,Y-y)+((!shaftPin&&Math.abs(X-x)<rx&&pinSpots.some(([u,v])=>Math.abs(u-x)<5&&Math.abs(v-y)>0&&Math.abs(v-y)<h*1.75))?14:0)
        if(cost>=score)return
        for(const [u,v,ww] of occupied){
          const dx=(ww+width)/2+2-Math.abs(X-u),dy=h+2-Math.abs(Y-v)
          if(dx>0&&dy>0)cost+=5000+dx*dy
        }
        if(cost>=score)return
        for(const [u,v] of pinSpots)if(Math.abs(X-u)<rx+3&&Math.abs(Y-v)<ry+3)cost+=170
        for(const [u,v] of segs)if(Math.abs(X-u)<rx+4&&Math.abs(Y-v)<ry+4)cost+=18
        if(cost<score){score=cost;bx=X;by=Y}
      }
      // Keep aligned rows visually ordered, particularly the tightly spaced C wing.
      const sign=y<=H/2?-1:1
      for(let direction of [x<W/2?-1:1,x<W/2?1:-1])consider(x+direction*(rx+7),y)
      for(let row=0;row<=4;row++){
        for(const dir of [sign,-sign])for(let dx of [0,-1,1,-2,2,-3,3,-4,4])
          consider(x+dx*width*.45,y+dir*(ry+6+row*(h+3)))
        for(let dir of [-1,1])consider(x+dir*(rx+7+row*width),y)
      }
      if(score>=5000)for(let u=rx+3;u<=W-rx;u+=6)for(let v=ry+3;v<=H-ry;v+=5)consider(u,v)
      occupied.push([bx,by,width])
      const color=main?'#cb462c':start?'#02255b':shaftPin?(high?'#6240ac':'#495c6e'):high?'#02255b':'#566980'
      const filled=main||start||shaftPin||high
      const label=describe(q)+' · '+subtitle(q)
      strokes+=ln([x,y],[bx,by],color,1.15)
      let inside=rect(-rx,-ry,width,h,filled?color:'#ffffff',filled?color:'#c3d1e2',5)
      if(shaftPin)inside+=svg('g','transform="translate('+(-rx+5)+' -7) scale(.58)" fill="none" stroke="white" stroke-width="2.3" stroke-linejoin="round"',glyphs[q.t==='elevator'?'Lift':'Stairs'])
      const maxWidth=width-(shaftPin?24:8)
      inside+=svg('text','x="'+(shaftPin?8:0)+'" y="'+fs*.34+'" font-size="'+fs+'" fill="'+(filled?'white':'#142642')+'" font-weight="700" text-anchor="middle" '+(fitText.measureText(name).width>maxWidth?'textLength="'+maxWidth+'" lengthAdjust="spacingAndGlyphs"':''),esc(name))
      const click=q.t==='corridor'?'data-action="threshold"':shaftPin?'data-action="transit"':'data-action="room"'
      const attrs='class="atlaspin" role="button" tabindex="0" aria-label="'+esc(label)+'" '+click+' data-i="'+q.i+'" transform="translate('+bx+' '+by+')"'
      labels+=svg('g',attrs,svg('title','',esc(label))+inside)
    }
    if(line.length>1)bg+=poly(line,'#ffffff',10)+poly(line,'#02255b',6.5)+arrows
    if(line.length)bg+=circ(line[0],5.2,'white','#02255b',3)+circ(line.at(-1),5.5,'#02255b','#fff',2)
    for(const q of arranged.reverse()){
      let main=q===ui.to,mark=q===ui.from||main||used(q)||q===focus
      const color=main?'#e14930':transit(q)?(mark?'#643dac':'#405c72'):mark?'#02255b':'#6c83a1'
      if(main)dots+=circ(anchor(q),10,'#f65d392e','#dc452c',1.5)
      dots+=circ(anchor(q),mark?5.2:2.9,color,'white',mark?1.7:1)
    }
    if(focus?.t==='corridor'&&Geo.inside(b,focus))dots+=circ(anchor(focus),7,'#fff','#02255b',3)
    el.innerHTML='<svg viewBox="0 0 '+W+' '+H+'" role="group" aria-label="'+esc(building(b)+' · '+floor(f))+'">'+bg+strokes+dots+labels+'</svg>'
  }
  const resize=new ResizeObserver(()=>requestAnimationFrame(plot))
  function update(){
    resize.disconnect()
    const leg=ui.result?.legs[ui.leg],step=steps[ui.step]
    let b=ui.plan?.b||leg?.q.b,f=ui.plan?.f||leg?.q.f
    const guide=!!(step&&ui.result&&ui.step>=0)
    const gate=b==='Gate'
    box.hidden=!b||ui.page!=='map'
    map.classList.toggle('split',!box.hidden&&!gate)
    map.classList.toggle('takeover',!box.hidden&&ui.fullPlan&&!gate)
    box.classList.toggle('gateonly',gate)
    if(box.hidden){box.innerHTML='';active=null;return}
    const focus=ui.plan?.q||step?.q
    active={b,f,leg,focus}
    const final=leg&&sameLevel(leg.q,ui.to),origin=leg&&sameLevel(leg.q,ui.from)
    const label=step?step.title:final?text(ui.to):origin?text(ui.from):focus?text(focus):leg&&transit(leg.last)?shaft(leg.last):t('floorPlan')
    const mode=guide?(ui.step+1)+' / '+steps.length:final?t('destFloor'):origin?t('fromFloor'):leg?t('midFloor'):t('floorPlan')
    const main=gate?t('gate'):building(b)+' · '+floor(f)
    const other=ui.result?ui.result.legs.filter(l=>l.q.b!=='Gate'):[]
    const done=ui.step===steps.length-1
    const toggles=gate?'':ib('grow-plan',t(ui.fullPlan?'shrinkPlan':'expandPlan'),ui.fullPlan?'Shrink':'Expand','icon')
    const close=ib(guide?'finish':'hide-plan',t(guide?'fitRoute':'hidePlan'),'X')
    const nav=guide?'<div class="travel">'+ib('previous',t('previous'),'ChevronRight','icon back',ui.step===0?'disabled':'')+
       '<span>'+esc(step.sub)+'</span>'+(done?ib('finish',t('ok'),'Check','icon'):ib('next',t('next'),'ChevronRight','icon'))+'</div>':''
    let tabs=''
    if(leg&&other.length>1&&!guide){
      tabs='<div class="stoplist" role="group" aria-label="'+t('selectFloor')+'">'+other.map((v,i)=>(i?icon('ChevronRight'):'')+
        acts('leg',subtitle(v.q),shortPlace(v.q),v.index===ui.leg?'stop on':'stop','data-i="'+v.index+'" aria-pressed="'+(v.index===ui.leg)+'"')).join('')+'</div>'
    }else if(!leg&&!gate){
      tabs='<div class="stoplist">'+Object.keys(graph.planes[b]).map(k=>acts('browse-plan',floor(k),shortLevel(k),k===f?'stop on':'stop','data-b="'+b+'" data-f="'+k+'"')).join('')+'</div>'
    }
    if(leg&&!guide&&other.length>2){
      const pos=other.indexOf(leg)
      const jump=(n,iconTitle)=>ib('leg',t(iconTitle),'ChevronRight','icon jump '+(n<pos?'back':''),other[n]?'data-i="'+other[n].index+'"':'disabled')
      const title=shortPlace(leg.q)+' ('+(pos+1)+'/'+other.length+')'
      tabs='<div class="longStops">'+tabs+'</div><div class="compactStops">'+jump(pos-1,'prevFloor')+
        picker('select-stop',t('selectFloor'),title,other.map((v,l)=>option(v.index,(l+1)+' · '+subtitle(v.q),leg.index)).join(''))+jump(pos+1,'nextFloor')+'</div>'
    }
    const helper=leg&&leg.after&&leg.after.b===b&&transit(leg.last)?landingTitle(leg.last,leg.after)+' · '+shaft(leg.last):
      leg&&leg.after?crossing(leg.last,leg.after):final?nearRooms(ui.to,8).slice(0,2).map(text).join(' · '):''
    const info=!guide&&helper?'<span class="aux">'+esc(final?t('arriveBy',helper):helper)+'</span>':''
    box.innerHTML='<div class="atlas-controls">'+toggles+close+'</div><div class="floorInfo"><div class="floor-ref"><span>'+esc(mode)+'</span><strong>'+esc(main)+'</strong></div>'+
      '<div class="floorTitle '+(final&&!guide?'dest':'')+'">'+icon(step?.key||(final?'MapPin':origin?'CircleDot':'Layers'))+esc(label)+'</div>'+info+tabs+nav+
      (!gate?'<p class="planNote">'+t('planNote')+'</p>':'')+'</div>'+(!gate?'<div class="drawing"></div>':'')
    const el=box.querySelector('.drawing')
    if(el){resize.observe(el);plot()}
    const stops=box.querySelector('.stoplist'),chosen=stops?.querySelector('.on')
    if(chosen){stops.scrollTop=chosen.offsetTop-stops.offsetTop-stops.clientHeight/2+chosen.clientHeight/2;stops.scrollLeft=chosen.offsetLeft-stops.offsetLeft-stops.clientWidth/2+chosen.clientWidth/2}
  }
  document.fonts.ready.then(plot)
  box.addEventListener('keydown',e=>{
    if(!e.target.matches('.atlaspin')||!['Enter',' '].includes(e.key))return
    e.preventDefault();handleButton(e.target)
  })
  return {update}
})()
"""


RENDER_JS = r"""/* Orthographic renderer. The illustrative facades are separate from survey coordinates.
   All floor plans, route positions and floor changes use the supplied graph. */
const CampusView = (() => {
  const canvas = document.getElementById('model'); let ctx = canvas.getContext('2d')
  const markerBox = document.getElementById('markers')
  const palette = {
    A:['#02255b','#e1ebfb','#b2ceee','#02255b'],
    B:['#4975d2','#e0eafa','#b4cdf1','#355fb4'],
    C:['#dd852c','#fff0cf','#ffc77e','#c26a19'],
    Gate:['#02255b','#dfebff','#acc7ed','#02255b']
  }
  const lot=[[-81,-50],[-21,-50],[-17,-59],[18,-59],[21,-50],[76,-50],[76,11],[88,15],[88,68],[-38,68],[-38,47],[-81,47]]
  const blocks=Geo.blocks
  const initial=-.211
  let view, w, h, zoom=1, turn=initial, pan=[0,0], scale, ox,oy, c,s,k,v, labels, hits, frame, lastSig
  const depths = {lowerLevel:-3,level1:2,level2:8,level3:14,level4:20,level5:26}
  const depth = (b,f)=> b==='Gate'?1:depths[f]||1
  const dark = (color,n) => {let val=parseInt(color.slice(1),16);return 'rgb('+[16,8,0].map(a=>Math.max(0,Math.min(255, (val>>a&255)+n))).join(',')+')'}
  function project(x,y,z=0){return [(x*c-y*s)*scale+ox,(-x*s*k-y*c*k-z*v)*scale+oy]}
  function center(r,z=0){return project((r[0]+r[1])/2,(r[2]+r[3])/2,z)}
  function boxPts(r,z){let [a,b,d,e]=r;return [[a,d,z],[b,d,z],[b,e,z],[a,e,z]]}
  function inset(r,d){return [r[0]+d,r[1]-d,r[2]+d,r[3]-d]}
  function points(P){return P.map(q=>project(...q))}
  function path(P,fill,stroke,lw=1,closed=true){
    if(!P.length)return
    ctx.beginPath();ctx.moveTo(...P[0]);for(let i=1;i<P.length;i++)ctx.lineTo(...P[i])
    if(closed)ctx.closePath()
    if(fill){ctx.fillStyle=fill;ctx.fill()}
    if(stroke){ctx.strokeStyle=stroke;ctx.lineWidth=lw;ctx.stroke()}
  }
  const poly=(P,col,stroke,lw)=>path(points(P),col,stroke,lw)
  const line=(P,col,wd)=>path(points(P),null,col,wd*scale,false)
  const flat=(r,z,col,stroke,lw)=>poly(boxPts(r,z),col,stroke,lw)
  function oval(x,y,rx,ry,col,stroke=null,lw=1){
    ctx.beginPath();ctx.ellipse(x,y,rx,ry,0,0,Math.PI*2);ctx.fillStyle=col;ctx.fill()
    if(stroke){ctx.strokeStyle=stroke;ctx.lineWidth=lw;ctx.stroke()}
  }
  function faces(r,a,b){
    let [x,X,y,Y]=r,arr=[]
    if(c>0)arr.push([[x,y],[X,y],1])
    else arr.push([[x,Y],[X,Y],-1])
    if(s>0)arr.push([[x,Y],[x,y],-1])
    else arr.push([[X,y],[X,Y],-1])
    return arr.map(([p,q,shade])=>({p,q,shade,quad:[[...p,a],[...q,a],[...q,b],[...p,b]]}))
  }
  function solid(r,a,b,col,side,edge){
    for(let f of faces(r,a,b))poly(f.quad,f.shade>0?side:edge)
    flat(r,b,col)
  }
  function shadow(dx,dy,blur,color,draw){
    ctx.save();ctx.shadowOffsetX=dx*scale*ratio();ctx.shadowOffsetY=dy*scale*ratio();ctx.shadowBlur=blur*scale*ratio();ctx.shadowColor=color;draw();ctx.restore()
  }
  function roundLot(dy,fill) {
    const p=points(lot).map(([x,y])=>[x,y+dy*scale])
    ctx.beginPath();ctx.moveTo((p[0][0]+p.at(-1)[0])/2,(p[0][1]+p.at(-1)[1])/2)
    p.forEach(([x,y],i)=>ctx.arcTo(x,y,...p[(i+1)%p.length],6*scale))
    ctx.closePath();ctx.fillStyle=fill;ctx.fill()
  }
  function textOnMap(word,x,y,z,size,ink,angle=0){
    let pt=project(x,y,z)
    ctx.save();ctx.translate(...pt);ctx.rotate(angle)
    ctx.fillStyle=ink;ctx.textAlign='center';ctx.textBaseline='middle';ctx.font='700 '+size+'px DM, Arial, sans-serif'
    ctx.fillText(word,0,0);ctx.restore()
  }
  function pitch(){
    // Field along Building C, with two touchlines, penalty areas and goal frames.
    const x=30,X=79,y=21,Y=58,m=(x+X)/2,n=(y+Y)/2
    flat([x-2,X+2,y-2,Y+2],0,'#d89772')
    for(let i=0;i<10;i++)flat([x+4.9*i,x+4.9*(i+1)+.05,y,Y],0,i%2?'#7aba75':'#83c47a')
    const white='#f7fff0e0'
    flat([x+1.5,X-1.5,y+1.5,Y-1.5],0,null,white,Math.max(1,scale*.22))
    line([[m,y+1.5],[m,Y-1.5]],white,.25)
    poly(Array.from({length:36},(_,i)=>[m+5.6*Math.cos(i*.17453),n+5.6*Math.sin(i*.17453)]),null,white,Math.max(1,scale*.22))
    oval(...project(m,n),scale*.34,scale*k*.34,white)
    for(let d of [1,-1]){
      let a=d===1?x+1.5:X-1.5
      for(const [wd,dep] of [[10,7],[5.3,2.7]])line([[a,n-wd],[a+d*dep,n-wd],[a+d*dep,n+wd],[a,n+wd]],white,.24)
      line([[a,n-3,0],[a,n-3,2.3],[a,n+3,2.3],[a,n+3,0]],'#fff',.4)
      for(let i=-3;i<=3;i++)line([[a,n+i,2.3],[a-1.3*d,n+i,0]],'#ffffffba',.2)
    }
  }
  const walks=[
    [[-31,-6],...Geo.outside.AG,[0,-49]],[[27,-6],...Geo.outside.BG,[0,-49]],[[0,20],...Geo.outside.CG,[0,-49]],
    [[-31,-6],...Geo.outside.AB,[27,-6]],[[27,-6],...Geo.outside.BC,[0,20]],
    [[-32,10],...Geo.outside.AC,[-22,14]],[[-24,-6],[-24,10]],[[-22,10],[-19,12],[0,12]],
    [[22,10],[23,15],[69,16]],[[26,14],[26,39]],[[0,-49],[0,-55]]
  ]
  function land(){
    shadow(.7,2.2,4.1,'#193d4333',()=>roundLot(1.7,'#a2bfaf'))
    roundLot(.85,'#c7e3d4');roundLot(0,'#cfe7c5')
    ctx.save();ctx.clip()
    flat([-73,66,-41,24],0,'#ddd4bb')
    flat([-32,27,-39,31],0,'#eae1cb')
    flat([-16,16,-58,-32],0,'#d1ccc2')
    for(let r of Object.values(blocks))flat(inset(r,-2.7),0,'#ededdf')
    for(let r of [[-70,-31,25,60],[5,22,-36,-10],[-20,-5,-34,-10],[-19,-6,-2,8],[5,18,-2,8],[-73,-34,-48,-39],[23,70,-48,-37]]){
      flat(r,0,'#fff7e4');flat(inset(r,.8),0,'#add398')
    }
    if(view.tour>=0){
      for(let a=-33;a<30;a+=2.25)line([[a,-41,0],[a,15,0]],'#96876521',.054)
      for(let a=-41;a<14;a+=2.25)line([[-33,a,0],[30,a,0]],'#96876521',.054)
    }
    for(const p of walks)line(p,'#d3c0a4',6.2)
    if(view.tour>=0){
      for(let a=-33;a<30;a+=2.25)line([[a,-41,0],[a,15,0]],'#96876521',.054)
      for(let a=-41;a<14;a+=2.25)line([[-33,a,0],[30,a,0]],'#96876521',.054)
    }
    for(const p of walks)line(p,'#f6eedf',5.5)
    for(let i=-12;i<=12;i+=3)flat([i,i+1.5,-56,-53],0,'#ffffffbd')
    if(view.tour!==1&&view.tour!==3)for(const [x,y] of [[-16,-2],[7,-10],[-12,-10],[9,-2],[-15,7],[8,8],[-19,-28],[13,-27]]){
      for(const xx of [x+.4,x+4.05]){
        solid([xx,xx+.18,y+.12,y+1.28],0,.61,'#564a39','#5d5445','#514a42')
        line([[xx,y+1.26,.1],[xx,y+1.3,2.05]],'#635444',.12)
      }
      solid([x,x+4.6,y,y+1.3],.6,.92,'#bc8558','#9d653c','#a9744b')
      for(let z of [1.35,1.77])solid([x,x+4.6,y+1.2,y+1.38],z,z+.35,'#cb9565','#a57148','#735035')
    }
    pitch()
    ctx.restore()
    for(let [x,y] of [[-15,3],[12,4],[-14,-14],[9,-20],[16,-16],[-10,-26]]){
      if(view.tour===1||view.tour===3||view.tour===2&&x>0)continue
      if(view.tour===0||view.tour===2||view.tour===4){
        solid([x-4.7,x+4.7,y-3.4,y+3.4],-.02,.47,'#91b877','#b8a58c','#8e8067')
        flat(inset([x-4.7,x+4.7,y-3.4,y+3.4],.5),.49,'#719b5c')
      }
      for(let j=0;j<9;j++){
        const ang=Math.PI*2*j/9
        oval(...project(x+3*Math.cos(ang),y+2.5*Math.sin(ang),.8),scale*1.42,scale*1.04,j%3===1?'#689e5c':'#86b673')
      }
    }
  }
  let seed=213
  function rand(){seed=(seed*16807)%2147483647;return seed/2147483647}
  const treeRows=[
    [-77,-33,-77,21,8],[-70,-45,-35,-45,5],[21,-44,67,-44,7],[71,-36,71,12,8],
    [-69,24,-35,24,5],[-73,28,-73,41,3],[-68,42,-32,42,6],[-32,60,23,64,8],
    [32,64,81,64,7],[84,21,84,58,6],[37,16,67,16,4],[-18,-27,-18,-15,3],
    [18,-31,18,-22,2],[-9,15,-9.7,15.8,2],[17,2,17,7,2],[-10,-51,-16,-51,2],[10,-51,16,-51,2]
  ]
  const trees=treeRows.flatMap(([x,y,a,b,n])=>Array.from({length:n},(_,i)=>{
    let t=i/(n-1);return [x+(a-x)*t+(rand()-.5)*2,y+(b-y)*t+(rand()-.5)*2,1.6+rand()*1.55,rand()]
  }))
  trees.push([-14,2,3.4,1],[9,-19,3.5,1],[-7,-31,2.6,1],[13,5,3.7,2],[-18,-.5,2.55,2],[23,-31,2.7,1],[-28,6,1.2,.28],[-29.5,5.4,1.45,.52],[-28.2,4.5,1,.6])
  function tree(x,y,r,p){
    const [X,Y]=project(x,y,0),R=r*scale
    oval(X+R*.63,Y+R*.2,R*1.28,R*k*.87,'#3277542b')
    line([[x,y,0],[x,y,r*1.9]],'#937b56',.48)
    if(p===2&&v>.1){
      for(let j=0;j<4;j++){
        let mid=Y-v*R*(1+j*.8),W=R*(1.24-j*.2)
        path([[X-W,mid],[X,mid-1.8*W],[X+W,mid],[X,mid+.25*W]],['#206e56','#307d55','#509368','#73ad6c'][j])
      }return
    }
    const greens = p>=1?['#c5798b','#eb9eb1','#ffc5d2']:[['#499866','#70b881','#97d58f'],['#358768','#52a67a','#7ac38b'],['#5a9d65','#89c77b','#afdd8d'],['#337d60','#4ca272','#72be83']][Math.floor(p*4)]
    let top=Y-(v>.1?v:.64)*R*1.57
    oval(X,top,R,R*1.08,greens[0]);oval(X-.12*R,top-.2*R,.92*R,.94*R,greens[1]);oval(X-.27*R,top-.43*R,.66*R,.62*R,greens[2])
    if(p===1)for(let i=0;i<8;i++)oval(X+Math.sin(i*.78)*R*.78,top-R*.24+Math.cos(i*.78)*R*.78,R*.41,R*.4,greens[1+i%2])
  }
  // Cream masonry, tall arched windows and recessed glazing from the courtyard.
  function facades(rect,bottom,top,floors,key){
    const height=(top-bottom)/floors
    for(const {p,q,shade,quad} of faces(rect,bottom,top)){
      const front=p[1]===rect[2]&&p[1]===q[1],east=p[0]===q[0]&&p[0]===rect[1],sun=shade>0
      const d=Math.hypot(q[0]-p[0],q[1]-p[1]),n=Math.round(d/(key==='A'?4.6:5.1))
      let a=(q[0]-p[0])/d, b=(q[1]-p[1])/d
      const at=(j,z)=>[p[0]+a*j,p[1]+b*j,z]
      const wall=(j,m,h,H,color)=>poly([at(j,h),at(m,h),at(m,H),at(j,H)],color)
      poly(quad,sun?'#f7ebcf':'#d5c7ac')
      wall(0,d,bottom,bottom+height,sun?'#e2d8c4':'#beaf96')
      for(let j=0;j<d;j+=2.5)for(let l=0;l<4;l++)wall(j+(l%2)*.7,Math.min(d,j+2.3+(l%2)*.7),bottom+1.3*l,bottom+1.3*l+1.2,(j+l)%4<2?'#ffffff35':'#927e6415')
      for(let row=0;row<floors;row++){
        let lo=bottom+row*height+1.15,hi=bottom+(row+1)*height-1.15
        for(let i=0;i<n;i++){
          let mid=d*(i+.5)/n,hw=(key==='A'?1.28:1.48)
          if(key==='C'&&front&&Math.abs(mid-d*.5)<6.4)continue
          if(key==='A'&&(front||east))continue
          if(key==='B'&&p[0]===rect[0]&&p[0]===q[0]&&Math.abs(at(mid,lo)[1]+6)<10.5)continue
          if(key==='B'&&front&&Math.abs(mid-d*.5)<8)continue
          if(key==='C'&&east&&Math.abs(mid-d*.5)<3.8)continue
          if(key==='C'&&front&&i%3!==1){
            hw=.91
            wall(mid-hw,mid+hw,lo,hi-.15,'#64838c')
            wall(mid-hw,mid+hw,hi-.5,hi-.15,'#374f5a')
            wall(mid-hw-.07,mid+hw+.07,lo-.17,lo,'#fdf8e6')
            continue
          }
          if(key==='C'&&front)hw=1.93
          if(key==='A'){
            wall(mid-hw,mid+hw,lo,hi,sun?'#779aa7':'#527783')
            wall(mid-hw,mid+hw,hi-.41,hi,'#35525e')
          }else{
            const arc=Array.from({length:9},(_,i)=>at(mid+hw*Math.cos(i*Math.PI/8),hi-.79+.8*Math.sin(i*Math.PI/8)))
            poly([at(mid-hw,lo),at(mid+hw,lo),...arc],sun?'#68939b':'#4d737b','#465859',Math.max(.48,.15*scale))
            wall(mid-hw,mid+hw,hi-.89,hi-.76,'#f5ede0')
          }
          wall(mid-.08,mid+.08,lo,hi,sun?'#fefaf0':'#dbd9c6')
          wall(mid-hw-.17,mid+hw+.17,lo-.19,lo,'#fff6dc')
          if((i+row)%3===1)wall(mid-hw+.11,mid-.15,lo+.09,hi-.82,'#a0bcc3')
        }
        wall(0,d,hi+.86,hi+1.05,sun?'#d6c7ac':'#b6aa95')
      }
      for(let j of [0,d-.78])wall(j,j+.78,bottom,top,sun?'#fff7e6':'#ebdcc1')
      wall(0,d,top-.63,top,sun?'#ab9b85':'#847d70')
    }
  }
  function glazing(r,lo,hi,cols,rows){
    solid(r,lo,hi,'#b6d3d0','#7ba7ad','#5b8f95')
    for(const {p,q} of faces(r,lo,hi)){
      const at=(u,h)=>[p[0]+u*(q[0]-p[0]),p[1]+u*(q[1]-p[1]),h]
      poly([at(0,lo),at(0,hi),at(.62,hi)],'#e2fffd35')
      for(let j=0;j<=cols;j++)line([at(j/cols,lo),at(j/cols,hi)],'#e2e7d9',.18)
      for(let j=0;j<=rows;j++){const z=lo+(hi-lo)*j/rows;line([at(0,z),at(1,z)],'#405e65',.16)}
    }
  }
  // A vertical plane in model space. Distances along a facade run horizontally,
  // heights run up from the courtyard. Each opening is drawn on that same plane.
  function faceSheet(x,y,ux=1,uy=0){
    const p=(u,z)=>[x+ux*u,y+uy*u,z]
    const panel=(a,b,l,h,col)=>poly([p(a,l),p(b,l),p(b,h),p(a,h)],col)
    const rule=(a,z,b,t,col,r=.16)=>line([p(a,z),p(b,t)],col,r)
    const arc=(u,w,z,rise)=>Array.from({length:17},(_,j)=>p(u+w*Math.cos(Math.PI*j/16),z+rise*Math.sin(Math.PI*j/16)))
    function brick(a,b,l,h,base='#e7dcc7'){
      panel(a,b,l,h,base)
      const col=['#eadcc3','#dbd0be','#d2c8b9','#ebe4d6','#f2e9d4','#e8d6b7','#e5dfd1','#d8d4c9']
      for(let j=0;l+j*.92<h-.2;j++){
        const z=l+j*.92
        for(let i=0,L=a-(j%2)*1.41;L<b;L+=2.85,i++){
          if(L+.06<b)panel(Math.max(a,L+.06),Math.min(b,L+2.85),z,Math.min(h,z+.86),col[(j*5+i*7+(i*j%7))%8])
        }
      }
    }
    function panes(a,b,l,h,cols,rows,frost=false){
      panel(a,b,l,h,frost?'#7899a7':'#526d7b')
      const dw=(b-a)/cols,dh=(h-l)/rows
      for(let i=0;i<cols;i++)for(let j=0;j<rows;j++){
        let u=a+i*dw,z=l+j*dh
        panel(u+.08,u+dw-.08,z+.09,z+dh-.1,['#b7d7e950','#87b7c846','#7399ad32','#c6e0e84a'][(i+2*j)%4])
      }
      poly([p(a,l),p(b-(b-a)*.15,h),p(a,h)],'#f5ffff23')
      for(let i=0;i<=cols;i++)rule(a+dw*i,l,a+dw*i,h,'#d2dde0',.13)
      for(let j=0;j<=rows;j++)rule(a,l+dh*j,b,l+dh*j,'#455963',.16)
    }
    function door(m,r,l,h){
      // Navy lintel, recessed double doors and two inset windows.
      panel(m-r-.24,m+r+.24,l,h+.2,'#485666')
      panel(m-r,m+r,l,h,'#143358')
      for(let d of [-1,1]){
        const u=m+(d===1?.11:-r+.13),e=u+r-.25
        panel(u,e,l+.34,h-.26,'#677d85')
        panel(u,e,l+.96,h-.26,'#b5cdcc')
        panel(u,e,l+.96,l+1.43,'#839e9e')
        poly([p(u,l+1.1),p(e,h-.26),p(u,h-.26)],'#dceafa6b')
        rule(m+d*.32,l+1.13,m+d*.32,l+1.8,'#fff0c8',.11)
      }
      panel(m-r-.32,m+r+.32,h,h+.42,'#02255b')
      rule(m-r,l,m+r,l,'#f7f1df',.13)
    }
    function sign(word,u,z,size,ink='#02255b'){
      if(!v)return
      const dx=ux*c-uy*s,dy=(-ux*s-uy*c)*k
      if(Math.abs(dx)<.085)return
      ctx.save();ctx.translate(...project(...p(u,z)));ctx.transform(Math.abs(dx),Math.sign(dx)*dy,0,v,0,0)
      ctx.textAlign='center';ctx.textBaseline='middle';ctx.fillStyle=ink;ctx.font='700 '+Math.max(.3,size*scale)+'px DM, Arial, sans-serif'
      ctx.fillText(word,0,0);ctx.restore()
    }
    function book(m,z,size){
      for(let d of [-1,1]){
        let a=(u,b)=>p(m+d*size*u,z+b*size)
        line([a(0,-.32),a(.41,-.04),a(.81,.08),a(1,.08),a(1,.91)],'#02255b',size*.135)
        line([a(0,-.06),a(.46,.17),a(.8,.25)],'#02255b',size*.105)
      }
    }
    return {p,panel,rule,arc,panes,door,sign,brick,book}
  }
  function steps(x,y,wide,n=5,high=1.55){
    for(let j=0;j<n;j++)solid([x-wide/2,x+wide/2,y-(n-j)*.83,y+.15],j*high/n,(j+1)*high/n,'#e7e4dc','#b1aba0','#9f9a8e')
  }
  function staircaseA(r,top){
    const [X,E,Y]=r
    const {panel,rule,door,panes,brick,sign}=faceSheet(0,Y-.05)
    brick(X,E,0,5.9)
    // Sparse openings on the side facing the street and a glazed stair tower.
    panel(X,E,5.9,top,'#e8e1d3')
    for(let z of [6,12,18,24,29.4])rule(X,z,E,z,'#cbc2b2',.12)
    for(let a of [-70,-66.5,-59,-55.5,-48]){
      for(let z of [19.3,25.1]){
        const ww=a===-48?1.28:2.6
        panel(a,a+ww,z,z+3.1,'#4d6069');panel(a+.14,a+ww-.12,z,z+2.75,'#91aab5')
        if(ww>2)rule(a+ww/2,z,a+ww/2,z+2.75,'#cbd2cc')
        rule(a-.11,z-.05,a+ww+.11,z-.05,'#fff7de',.2)
      }
    }
    for(let u of [-69,-63,-57,-51]){
      panes(u,u+2.7,13.7,15.1,1,1)
    }
    for(let a of [-70,-64,-48])panes(a,a+2.3,1.4,4.25,1,1)
    panel(-59.2,-51.2,5.98,10.9,'#cec4b3')
    for(let u of [-58.6,-53.1])panes(u,u+1.38,7.49,9.71,1,1)
    door(-55.15,1.62,6,9.98)
    solid([-58.3,-52,Y-1.15,Y],10.3,10.7,'#c7d7d7','#7d9399','#657983')
    panel(-42.6,E,0,top,'#cac1b1')
    const a=E-9.7,b=E-.67,y=Y-1.1
    solid([a,b,y,Y+.1],.1,top-.4,'#e6e3dc','#577985','#406075')
    const glass=faceSheet(0,y-.05)
    for(let i=0;i<5;i++){
      const low=i*5.85+.25
      glass.panel(a,b,low,low+.32,'#e0e6e2')
      if(i===4)break
      for(let j=0;j<2;j++){
        const left=j?b-1:a+1,dir=j?-1:1,z=low+2.92*j
        for(let f=0;f<10;f++){
          const tx=left+dir*f*.69
          glass.panel(tx,tx+dir*.74,z+f*.292,z+f*.292+.27,'#ddd6c3')
        }
        glass.rule(left,z+.91,left+6.9*dir,z+3.83,'#d0ded9',.11)
        glass.rule(left,z-.08,left+6.9*dir,z+2.84,'#e0e6df',.32)
      }
    }
    glass.panel(a,b,0,top-.4,'#71b0ce40')
    poly([[a,y,7],[b,y,top-1.9],[a,y,top-1.9]],'#e5fdff2a')
    for(let i=0;i<=4;i++)glass.rule(a+i*(b-a)/4,0,a+i*(b-a)/4,top-.4,'#cadadd',.16)
    for(let i=0;i<=10;i++)glass.rule(a,i*2.94,b,i*2.94,'#3b5267',.11)
    solid([a-.25,b+.25,y-.1,Y+.1],top-.42,top,'#fdf8e9','#ddd8ca','#9c9992')
    // Left-to-right rise with a masonry parapet, then a level landing.
    const x0=-69.2,x1=-56.7,x2=E-5.4,L=6.0,edge=Y-4
    solid([x1,x2,edge,Y],0,L,'#f3eee4','#bfb5a5','#a89f90')
    for(let j=0;j<17;j++){
      const x=x0+(x1-x0)*j/17
      solid([x,x+(x1-x0)/17+.02,edge,Y],0,L*(j+1)/17,'#f4eee2','#a59b8c','#a59b8c')
    }
    for(let j=0;j<17;j++)line([[x0+(x1-x0)*j/17,Y-.11,L*(j+1)/17],[x0+(x1-x0)*j/17,edge+.5,L*(j+1)/17]],'#a9a095',.12)
    const w=new Array(2).fill(0).map((_,i)=>[[x0,edge+i*.39,1.38],[x1,edge+i*.39,L+1.38],[x2,edge+i*.39,L+1.38]])
    poly([[x0,edge,.12],[x2,edge,.12],...w[0].slice().reverse()],'#d2c6b2')
    for(let x=x1+.8;x<x2;x+=4)line([[x,edge,.15],[x,edge,L+1.3]],'#b9b19e',.1)
    poly([...w[0],...w[1].slice().reverse()],'#fffdf1')
    line(w[0],'#faf8ee',.27)
    line([[x0,edge,.58],[x1,edge,L+.58],[x2,edge,L+.58]],'#b7aa97',.14)
    solid([x2-.1,x2+.04,edge,Y],.1,L+1.34,'#fff','#b6ac9f','#aca48f')
  }
  function atriumA(r,top){
    const X=r[1],at=-6
    const wall=faceSheet(X,0,0,1)
    // A's left wing has paired classroom windows and a high name band.
    wall.panel(-32.45,-16,5.8,top-.63,'#d4ccbe')
    for(let u of [-31.6,-26.75,-21.9]){
      wall.panes(u,u+3,1,4.68,2,1)
      wall.panes(u,u+2.79,8.25,9.86,1,1)
      wall.panes(u,u+3.25,14.4,17.85,2,1)
      wall.panes(u,u+3.25,20,23.4,2,1)
    }
    for(let z of [6,11.85,18.7,24.63])wall.rule(-32.45,z,-16,z,'#beb6ac',.095)
    wall.sign('Shanghai Community',-24.35,27.7,1.3)
    wall.sign('International School',-24.35,26.19,1.27)
    wall.panel(-16,17.8,.8,top,'#d4cbbc')
    wall.brick(-16,17.8,.8,5.9,'#b9b09f')
    wall.panel(-16,5.2,19.8,top,'#eae9e2')
    for(let z of [21,25])wall.rule(-16,z,5,z,'#c8c8be',.13)
    for(let y=-15;y<6;y+=4.9)wall.rule(y,19.8,y,top,'#cecec5',.15)
    wall.panes(-14,2,1.45,20.3,6,6,true)
    for(let z of [6.44,12.54,18.3])wall.panel(-14,2,z,z+1.2,'#c5d7dc95')
    const tower=faceSheet(X+.8,0,0,1)
    solid([X,X+.8,2,14],.3,top+1,'#efe7d6','#bdb4a6','#c8beae')
    tower.brick(2,14,.6,5.95)
    for(let z of [6.9,12.8,18.9])tower.panes(4.4,5.9,z,z+2.8,1,1)
    tower.sign('SCIS',8,25.4,1.85);tower.book(8,27.5,1.1)
    tower.sign('Upper',6.68,4.15,.92);tower.sign('School',6.68,3.12,.92)
    for(let j=0;j<6;j++)solid([X,X+6.3-j*.86,at-11.9,at+12.8],j*.26,(j+1)*.26,'#e6e3db','#a9a195','#a7a298')
    wall.door(at,2.1,1.56,5.76)
    solid([X,X+2.5,at-3,at+3],5.97,6.4,'#dce9e7','#839b9c','#80979e')
    for(let j=13;j>=0;j--){
      const u=at-10+j*1.1+(j>=7?5.1:0)
      const col=['#cf3b39','#3774b7','#efba40','#258352','#e64c41','#355485','#e87b38'][j%7]
      line([[X+1,u,1.6],[X+1,u,7]],'#e6edf2',.115)
      poly([[X+1,u,6.9],[X+2.1,u+.67,6.4],[X+2.1,u+.67,3.8],[X+1,u,4.15]],col)
      line([[X+1,u,5.75],[X+2.1,u+.67,5.32]],'#fff5d9',.3)
    }
    tower.door(10,1.42,.4,4.68)
  }
  function bEntry(r,top){
    const [x,X,y,Y]=r
    if(c>0){
      const mid=(x+X)/2,f=y-2
      solid([mid-9,mid+9,f,y],.5,top+.8,'#efe6d9','#e3d6bf','#af9e88')
      const a=faceSheet(mid,f)
      a.brick(-9,9,.5,top+.6)
      a.panes(-5.85,5.85,2.1,top-4.2,5,4,true)
      a.sign('SCIS',0,top-1.55,1.95)
      a.rule(-9,top+.6,9,top+.6,'#887a6d',.43)
    }
    if(s>0){
      const face=x-2.2,m=-6,T=top+2.1
      solid([face,x,m-9.9,m+9.9],0,T,'#f6e9d5','#c5bca9','#d0c8b5')
      const f=faceSheet(face,m,0,-1)
      f.brick(-9.9,9.9,.1,T,'#c3b198')
      poly([f.p(-6.3,T),f.p(0,T+3.4),f.p(6.3,T)],'#e2d4bf')
      line([f.p(-10,T),f.p(-6.3,T),f.p(0,T+3.4),f.p(6.3,T),f.p(10,T)],'#766c5f',.54)
      line([f.p(-9.9,T-.48),f.p(-6.3,T-.48),f.p(0,T+2.92),f.p(6.3,T-.48),f.p(9.9,T-.48)],'#fcf8ed',.27)
      poly([f.p(-4.6,0),f.p(4.6,0),...f.arc(0,4.6,13.1,1.72)],'#696156')
      f.panes(-3.25,3.25,.12,12.7,4,4)
      f.door(0,2,.35,4.25)
      for(let a of [-8.1,6.1])for(let j of [6.5,12.35])f.panes(a,a+2,j,j+3.22,2,1)
      f.sign('SCIS',0,16.63,2.05);f.book(0,19,1.32)
    }
    // The courtyard canopy ends beside B. The gate approach is open to the sky.
    if(s>0||Math.abs(s)<.43){
      const f=x-5.35,lo=-24,hi=6,H=4.85
      flat([f,x,lo,hi],H,'#a0c3d399')
      for(let level of [lo,hi])line([[f,level,H],[x,level,H]],'#f5f2e9',.33)
      for(let j=0;j<=12;j++){
        let yy=lo+(hi-lo)*j/12
        if(j%2===0&&Math.abs(yy+6)>2)solid([f-.19,f+.19,yy-.25,yy+.25],0,H,'#fff','#f8f6ef','#dce1df')
        line([[f,yy,H],[x,yy,H]],'#eef0e8',.19)
      }
      line([[f,lo,H],[f,hi,H]],'#fffdf6',.67)
      line([[f,lo,H+.32],[f,hi,H+.32]],'#93a7b2',.15)
    }
  }
  function cEntry(r,top){
    const [x,X,y,Y]=r
    if(s<0)glazing([X-.2,X+1.8,38,46],0,top-3.6,4,5)
    if(c<=0)return
    // A limestone clock tower projects into the courtyard in line with the gate.
    const b=y-4,T=top+2.8,cap=T+5.25,a=7.2
    const f=faceSheet(0,b)
    const ledge=faceSheet(0,y)
    ledge.panel(x,X,top-6.25,top-5.48,'#736d63')
    ledge.rule(x,top-5.46,X,top-5.46,'#d9cbaf',.38)
    solid([-a,a,b,y+.1],.55,T,'#ddd4c5','#e7dbbf','#bcb29f')
    f.brick(-a,a,.55,T)
    poly([[-a,b,T],[0,b,cap],[a,b,T]],'#e6dbc6')
    for(let i=1;i<=6;i++)f.rule(-a*(1-i/7),T+i*.75,a*(1-i/7),T+i*.75,'#d6ccbb',.095)
    const side=s<0?a:-a
    poly([[0,b,cap],[0,b+7,cap],[side,b+7,T],[side,b,T]],'#8f6e5b')
    line([[-a-.4,b,T],[0,b,cap+.24],[a+.4,b,T]],'#807868',.57)
    line([[-a-.35,b-.1,T-.23],[0,b-.1,cap-.11],[a+.35,b-.1,T-.23]],'#fcf7eb',.42)
    // Tall glazing above a separate recessed doorway. The ground path continues
    // through these doors into the center of C's front corridor.
    poly([f.p(-4.15,1.41),f.p(4.15,1.41),...f.arc(0,4.15,top-4,1.1)],'#393e42')
    f.panes(-3.98,3.98,5.7,top-4,6,6)
    for(let z of [6,11,15.8])f.panel(-3.98,3.98,z,z+.75,'#a5b8b4ac')
    f.panes(-3.95,3.95,1.49,5.56,4,2)
    f.door(0,1.97,1.54,5.54)
    f.rule(-4.11,5.94,4.11,5.94,'#172947',.31)
    f.sign('SCIS',0,top-1.4,2.18)
    f.book(0,top+.59,.91)
    ledge.sign('Lower School',10.24,5.47,.72)
    if(c>.18){
      const [cx,cy]=project(0,b-.22,T+.96),radius=1.77*scale
      ctx.save();ctx.translate(cx,cy);ctx.transform(c,-s*k,0,v,0,0)
      oval(0,0,radius+.19*scale,radius+.19*scale,'#776c63')
      oval(0,0,radius,radius,'#fffcf4','#233854',.18*scale)
      for(let j=0;j<12;j++){
        const angle=j*Math.PI/6
        path([[Math.cos(angle)*radius*.76,Math.sin(angle)*radius*.76],[Math.cos(angle)*radius*.92,Math.sin(angle)*radius*.92]],null,'#233854',.15*scale,false)
      }
      path([[-radius*.53,-radius*.34],[0,0],[radius*.48,-radius*.68]],null,'#122d52',.22*scale,false)
      oval(0,0,.14*scale,.14*scale,'#243656')
      ctx.restore()
    }
    steps(0,b,14,6,1.54)
    for(let side of [-1,1]){
      let xx=side*7.38
      solid([xx-.87,xx+.87,b-1,b+.77],0,1.56,'#f8efda','#c0b4a3','#aca18e')
      oval(...project(xx,b-.15,2.2),.84*scale,1.01*scale,'#ac664b')
      for(let j=0;j<3;j++)oval(...project(xx+(j-1)*.48,b-.15,3.3+(j===1?.7:0)),.75*scale,1*scale,'#4d855b')
    }
  }
  function portico(key,r,top){
    if(key==='A'){
      if(c>0)staircaseA(r,top)
      if(s<0)atriumA(r,top)
    }
    if(key==='B')bEntry(r,top)
    if(key==='C')cEntry(r,top)
  }
  function plazaWing(){
    const [x,X,y,Y]=Geo.plaza
    solid(Geo.plaza,0,11.75,'#eae3d3','#e4ddc9','#bfb6a6')
    if(c>0){
      const f=faceSheet(0,y)
      f.brick(x,X,0,11.75)
      f.panes(-24.65,-11.7,1.05,5.12,6,2)
      f.panes(-20.75,-11.8,6.86,10.87,4,2,true)
      f.door(-22,1.68,1.02,4.99)
      f.sign('PLAZA',-17.25,5.79,1.03)
      f.rule(x,6.31,X,6.31,'#afaa99',.22)
      f.rule(x,11.37,X,11.37,'#8f866f',.19)
      steps(-22,y,8.5,4,1.02)
      line([[-26,y-3,1.07],[-26,y,2.1]],'#8b9394',.15)
    }
    if(s<0){
      const f=faceSheet(X,0,0,1)
      f.panes(y+.7,y+7.4,6.9,10.87,3,2)
      f.panes(y+.7,y+7.4,1,5,3,2)
    }
    solid(inset(Geo.plaza,-.32),11.7,12.22,'#dedbd0','#f8f0df','#b8b5a7')
  }
  function glazedBridge(){
    // One enclosed span at 3F. The two lower storeys end at Plaza's stone wall.
    const [[x,y],[u,w]]=Geo.span
    const d=Math.hypot(u-x,w-y)
    const f=faceSheet(x,y-1.82,(u-x)/d,(w-y)/d)
    const base=12.28,top=17.96
    const pt=(t,z,dy=0)=>[x+(u-x)*t,y-1.82+(w-y)*t+dy,z]
    if(c<=0){
      const back=faceSheet(x,y+2.1,(u-x)/d,(w-y)/d)
      back.panel(0,d,base,top,'#c2b59f')
      back.panes(.31,d-.31,base+.91,top-.75,7,1)
    }else{
      f.panel(0,d,base,top,'#d4c8b3')
      f.panes(.2,d-.25,base+1.05,top-.71,8,1)
      for(let i=0;i<9;i++)f.rule(i*d/8,base+.8,i*d/8,top-.41,'#d6cdbb',.24)
      f.rule(0,base+1.8,d,base+1.8,'#819390',.14)
      f.rule(0,base,d,base,'#978e7d',.26)
      f.rule(0,top,d,top,'#f4efe4',.32)
    }
    poly([pt(0,top),pt(1,top),pt(1,top,4),pt(0,top,4)],'#d7d8d3')
    if(s<0)poly([pt(1,base),pt(1,top),pt(1,top,4),pt(1,base,4)],'#b0a694')
    // End of the corridor is flush with C, with no second floor crossing.
    solid([-14.25,-10.65,19.1,24.3],base,top,'#d7d8d3','#b9b2a7','#aaa699')
    if(c>0)faceSheet(0,19.08).panes(-14.05,-11,base+1,top-.78,2,1)
    if(s<0)faceSheet(-10.64,0,0,1).panes(19.4,23.8,base+1,top-.76,2,1)
  }
  function plaza(){
    const bridge=view.floor==='level3',lower=['level1','level2'].includes(view.floor)
    ctx.save()
    if(view.floor!=='all'||!v){
      if(lower||view.floor==='all')flat(Geo.plaza,.82,palette.C[1],palette.C[0],1.3)
      if(bridge||view.floor==='all'){
        const path=Geo.span.map(([a,b])=>[a,b,.9])
        line(path,'#b2a797',4);line(path,'#f9f5ec',3.4);line(path,'#84a3ba',1.9)
      }
    }else{
      if(view.path)ctx.globalAlpha=.31
      plazaWing()
      glazedBridge()
    }
    ctx.restore()
    if(!bridge&&(lower||view.floor==='all')){
      const roofZ=view.floor==='all'&&v?12:1
      hits.push([points(boxPts(Geo.plaza,roofZ)),'C'])
      if(roofZ>1)for(let face of faces(Geo.plaza,0,roofZ))hits.push([points(face.quad),'C'])
    }
  }

  function roof(key,r,z){
    const [x,X,y,Y]=r
    if(key==='C'){
      // Two terracotta ridges end in gables at the side of the playing field.
      const ends=s<0?X:x
      for(let j of (c>=0?[1,0]:[0,1])){
        let lo=y+(Y-y)*j/2,hi=lo+(Y-y)/2,m=(lo+hi)/2
        poly([[ends,lo,z],[ends,m,z+3],[ends,hi,z]],'#e5d9bb')
        for(let [yy,fill] of [[lo,'#ad765c'],[hi,'#915949']]){
          poly([[x,yy,z],[X,yy,z],[X,m,z+3],[x,m,z+3]],fill)
          for(let l=x+1;l<X;l+=1.8)line([[l,m,z+3],[l,yy,z]],'#ffdda42b',.17)
        }
        line([[x,m,z+3],[X,m,z+3]],'#d89b76',.38)
        line([[ends,lo,z],[ends,m,z+3],[ends,hi,z]],'#fff9e6',.5)
      }
      return
    }
    flat(inset(r,.5),z,'#c7c4b6');flat(inset(r,1.2),z,'#e9e7dd')
    const wing=[x+4,X-5,y+4,Y-7]
    solid(wing,z,z+1.4,'#fcfaf2','#c0bcb1','#acac9f')
    flat(inset(wing,.7),z+1.4,key==='A'?'#e0e2de':'#ccd5d2')
    for(let k=y+6;k<Y-7;k+=2.7)line([[x+5,k,z+1.4],[X-6,k,z+1.4]],'#f6f8f4',.27)
    for(let a of [0,1]){
      let vr=[x+7+a*6,x+12+a*6,Y-19,Y-9]
      solid(vr,z+1.4,z+2.8,'#f4fafa','#b5bfbc','#9aabae')
      for(let i=0;i<2;i++)oval(...project((vr[0]+vr[1])/2,Y-16.5+i*5,z+2.9),1.5*scale,1.5*k*scale,'#93a6a6','#f2f7f1',.6)
    }
    if(key==='A')for(let i=0;i<2;i++){
      let rr=[X-21,X-8,y+7+i*5.5,y+11+i*5.5]
      solid(rr,z+1.45,z+2.3,'#89a9b2','#557989','#6d889b')
      for(let l=X-20.9;l<X-8;l+=3.12)line([[l,rr[2],z+2.4],[l,rr[3],z+2.4]],'#e2f1ef',.25)
    }
  }
  const layer=document.createElement('canvas')
  function shell(key,r,z){
    let n={A:5,B:3,C:4}[key]
    solid(inset(r,-.5),0,.7,'#e2dacc','#b6b0a3','#aea494')
    if(v>.1)facades(r,.7,z,n,key)
    solid(inset(r,-.48),z,z+.5,'#f7f3e7','#fffaf0','#d9d1ba')
    roof(key,r,z+.5)
    if(v>.1)portico(key,r,z)
  }
  function building(key,r){
    const active=view.path?.some(q=>q.b===key)
    const top={A:30,B:18,C:23.5}[key]
    const high=v>.1?top:0
    if(!view.path&&v>.1)shell(key,r,high)
    else if(!view.path){flat(r,.15,palette[key][1],palette[key][3],1.2);flat(inset(r,1),.15,'#ffffff80')}
    else{
      // Composite the entire exterior once so overlapping windows and walls
      // do not accidentally cancel out the cutaway.
      const base=ctx
      if(layer.width!==canvas.width||layer.height!==canvas.height){layer.width=canvas.width;layer.height=canvas.height}
      ctx=layer.getContext('2d');ctx.setTransform(1,0,0,1,0,0);ctx.clearRect(0,0,layer.width,layer.height)
      ctx.setTransform(ratio(),0,0,ratio(),0,0);ctx.lineJoin=ctx.lineCap='round'
      if(v>.1)shell(key,r,high);else flat(r,.1,palette[key][1],palette[key][0],1.2)
      ctx=base;ctx.save();ctx.globalAlpha=active ? .34 : .65;ctx.drawImage(layer,0,0,w,h);ctx.restore()
      if(active){
        for(const f of Object.keys(view.planes[key])){
          let z=depth(key,f)
          if(v>.1){
            flat(r,z,'#f7ffff15','#5b787c50',.85)
            for(const [x,y] of boxPts(r,z))line([[x,y,0],[x,y,top]],'#49697024',.12)
          }
        }
      }
    }
    hits.push([points(boxPts(r,high)),key])
    if(v>.1)for(let face of faces(r,0,high))hits.push([points(face.quad),key])
    return high
  }
  function gate(){
    for(let x of [-8,5]){
      solid([x,x+3,-52,-47],0,6.8,'#f7faf8','#e2d6bd','#b8ae95')
      solid([x-.3,x+3.3,-52.3,-46.7],6.8,7.6,'#dddac6','#143964','#091e3f')
    }
    solid([-8.4,8.4,-52,-47],5.6,7.2,'#688ab1','#02255b','#071e42')
    solid([8,14,-51,-45],0,4,'#e2d5c7','#fffdf9','#99b4b8')
    solid([7.5,14.5,-51.5,-44.5],4,4.7,'#6b8ab0','#02255b','#0e2a55')
    if(v>.1&&c>.5)textOnMap('SCIS',0,-52,6.4,1.5*scale,'#fff',Math.atan2(-s*k,c))
    hits.push([points(boxPts(blocks.Gate,4)),'Gate'])
  }
  // The five close-ups are alternate cameras on the same campus model.
  // The scene is refitted for portrait and landscape without stretching it.
  const cameras=[
    {at:[-2,20,13],turn:-.115,tilt:.20,span:65,height:40,b:['C','A']},
    {at:[-23,15,9],turn:-.31,tilt:.305,span:41,height:30,b:['A','C']},
    {at:[-31,-6,13],turn:-1.36,tilt:.18,span:57,height:40,b:['A']},
    {at:[-53,-33,13],turn:-.14,tilt:.445,span:52,height:44,b:['A']},
    {at:[25,-8,10],turn:1.24,tilt:.265,span:55,height:33,b:['B']}
  ]
  function visitorCamera(){
    const cam=cameras[view.tour]
    const available=Math.max(h-(document.querySelector('.tourcard')?.offsetHeight||115)-46,75)
    c=Math.cos(cam.turn);s=Math.sin(cam.turn);k=cam.tilt;v=Math.sqrt(1-k*k)
    scale=Math.min(w/(w<540&&view.tour===0?52:cam.span),available/cam.height)
    ox=0;oy=0
    const [x,y]=project(...cam.at)
    ox=w/2-x;oy=available*.5-y+6
  }
  function model(){
    const jobs=[],tour=view.tour>=0,cam=cameras[view.tour]
    const add=(x,y,fn)=>jobs.push({d:-s*x-c*y,fn})
    for(let key of ['A','B','C']){
      if(tour&&!cam.b.includes(key))continue
      let r=blocks[key]
      let cast=[[r[0],r[2]],[r[1],r[2]],[r[1]+5,r[2]-4],[r[1]+5,r[3]-4],[r[1],r[3]],[r[0],r[3]]]
      poly(cast,view.path?'#516a7e13':'#3445622a')
      add((r[0]+r[1])/2,(r[2]+r[3])/2,()=>{
        let top=building(key,r)
        if(!tour&&!hasEnd(key))label(key,center(r,top+2))
      })
    }
    if(!tour||cam.b.includes('C'))add(-21,18,plaza)
    if(!tour)add(0,-49,gate)
    for(let q of trees){
      if(tour&&view.tour===0&&q[0]<0)continue
      if(tour&&(q[2]>3||q[1]<-33||q[0]<-32||q[0]>26||view.tour===1||view.tour===3))continue
      if(tour&&view.tour===2&&Math.abs(q[1]+6)<12)continue
      if(tour&&view.tour===0&&q[1]<3)continue
      if(tour&&view.tour===4&&q[1]<4)continue
      add(q[0],q[1],()=>tree(...q))
    }
    jobs.sort((a,b)=>a.d-b.d).forEach(a=>a.fn())
    if(tour){
      if(view.tour===1) {
        const ps=[[-31.16,10,1],[-29,10,.18],[-26,10,.18],[-22,10,.18],[-22,13.88,1.14]]
        line(ps,'#ffffff',.57)
        ctx.save();ctx.setLineDash([.52*scale,.49*scale])
        line(ps,'#12396a',.31);ctx.restore()
        for(const q of [ps[0],ps.at(-1)])oval(...project(...q),.34*scale,.34*scale,'#02255b','#fff',.14*scale)
      }
      return
    }
    if(!hasEnd('Gate'))label('Gate',project(0,-49,10))
    if(!view.path&&w>480&&c>.7)textOnMap(view.t('field'),59,51,.1,Math.min(16,Math.max(10,scale*2.65)),'#215b38',Math.atan2(-s*k,c))
    if(!view.path&&c>.65&&w>700&&v>.1&&zoom<1.55&&view.to?.name!=='PLAZA'&&view.from?.name!=='PLAZA'){
      const room=view.nodes.find(q=>q.name==='PLAZA')
      const [a,b]=project(-22,14,4)
      if(room)label('C',[a-13,b+49],room,'mini','',[a,b,'#253e60'])
    }
    if(view.path)cutaway()
  }

  function cutaway(){
    const legs=view.result.legs
    for(let leg of legs.filter(l=>l.q.b!=='Gate').sort((a,b)=>floorIndex(a.q.f)-floorIndex(b.q.f))){
      const {q}=leg,hot=view.leg===leg.index, show=hot||(!legs.some(l=>l.index===view.leg&&l.q.b===q.b)&&leg.points.length>1)
      const z=depth(q.b,q.f),r=blocks[q.b]
      if(q.b==='C'&&(q.f==='level1'||q.f==='level2')&&show)flat(Geo.plaza,z,'#f7faffc7','#426797',1)
      if(show||v>.1)flat(inset(r,.7),z,show?'#f5f9ffce':'#dcecff55',show?'#02255b':'#02255b61',show?1.7:1.05)
      if(show){
        let qs=view.nodes.filter(p=>sameLevel(p,q)&&Geo.inside(q.b,p))
        for(const group of Geo.corridors(qs)){
          let ps=group.map(p=>coords(p,true))
          line(ps,'#96aaca',1.65);line(ps,'#ffffff',1.24)
        }
        for(const p of qs.filter(p=>p.t!=='corridor')){
          let [x,y]=coords(p,true),at=project(x,y,z),end=p===view.to||p===view.from
          const col=transit(p)?'#7551af':end?(p===view.from?'#02255b':'#e15031'):palette[p.b][0]
          flat([x-1.42,x+1.42,y-1.55,y+1.55],z,col+(end?'ee':'63'),col,.7)
          if(end)oval(...at,7,7,col,'#fff',1.4)
          if(hot&&p.t==='classroom'&&!end&&zoom>=1.25)label(q.b,[at[0],at[1]-5],p,'mini')
          if(!transit(p))hits.push([[...at,Math.max(5,scale*.9)],p])
        }
      }
    }
  }
  function hasEnd(key){return [view.from,view.to].some(q=>q&&q.b===key)}
  function label(key,[x,y],room=null,kind='',color='',anchor=null){
    const name=room?view.name(room)+(view.path&&room.b!=='Gate'&&kind!=='mini'?' · '+shortLevel(room.f):''):view.building(key)
    const main=kind==='from'||kind==='to'
    let mark=main?view.icon(kind==='from'?'CircleDot':'MapPin'):kind==='mini'?'':'<span class="badge" aria-hidden="true">'+(key==='Gate'?view.icon('Landmark'):key)+'</span>'
    const cls='maplabel '+(main?'endpoint':kind)
    const action=room?'data-action="room" data-i="'+room.i+'"':'data-action="building" data-b="'+key+'"'
    const bg=color||(kind==='from'?'#02255b':kind==='to'?'#dc5138':palette[key][0])
    if(x<-60||x>w+60||y<-20||y>h+55)return
    labels.push({x,y,anchor,priority:main?0:kind==='mini'?3:1,html:'<button class="'+cls+'" style="--color:'+bg+';" '+action+'>'+mark+'<span>'+view.esc(name)+'</span></button>'})
  }
  function coords(q,raised=true) {
    return [...Geo.pos(q),raised?depth(q.b,q.f):.8]
  }
  function plan(){
    const f=view.floor
    const renderNodes=view.nodes.filter(q=>q.f===f)
    for(let key of ['A','B','C']){
      let r=blocks[key]
      if(!view.planes[key][f]){flat(r,.1,'#f5f8fbaa','#b7c6d8',1);continue}
      const colors=palette[key]
      solid(inset(r,-.5),.1,.75,colors[0],colors[3],colors[3])
      flat(r,.8,colors[1])
      hits.push([points(boxPts(r,1)),key])
      if(!hasEnd(key)&&zoom<1.75)label(key,center(r,1.1))
    }
    plaza()
    for(let group of ['A','B','C'].flatMap(id=>Geo.corridors(renderNodes.filter(q=>q.b===id)))){
      const pts=group.map(p=>coords(p,false))
      line(pts,'#b4c8c8',2.3);line(pts,'#fff',1.8)
    }
    if(f==='level1'&&!hasEnd('Gate'))label('Gate',project(0,-49,1))
    for(let q of renderNodes) {
      const [x,y]=project(...coords(q,false))
      if(q.t==='classroom'){
        let color=palette[q.b][3],rad=Math.max(3,Math.min(scale*.68,6))
        oval(x,y,rad,rad,color,'#fff',1.6)
        hits.push([[x,y,Math.max(rad,10)],q])
        if(zoom>=1.45&&q!==view.from&&q!==view.to&&q.b!=='Gate')label(q.b,[x,y-8],q,'mini')
      }else if(transit(q)&&q.b!=='Gate'){
        ctx.fillStyle='#7044a8';ctx.fillRect(x-5,y-5,10,10)
        ctx.strokeStyle='white';ctx.lineWidth=1.4;ctx.strokeRect(x-5,y-5,10,10)
      }
    }
  }
  function route(){
    const full=view.floor==='all', seq=view.path||[],active=seq.length>0
    const show=q=>full||q.f===view.floor
    const at=q=>project(...coords(q,full))
    const seg=[]
    for(let i=1;i<seq.length;i++){
      let a=seq[i-1],b=seq[i]
      if(show(a)&&show(b)){
        const ps=[at(a),...Geo.bends(a,b).map(([x,y])=>project(x,y,full?1:.8)),at(b)]
        for(let j=1;j<ps.length;j++)seg.push({a,b,p:ps[j-1],q:ps[j],rise:a.f!==b.f})
      }
    }
    const width=Math.max(4,Math.min(7,scale*1.12))
    for(const {p,q} of seg)path([p,q],null,'white',width+4,false)
    for(const {p,q,rise} of seg)path([p,q],null,rise?'#774dc2':'#02255b',width,false)
    let d=0
    for(const {p,q,rise} of seg){
      const dx=q[0]-p[0],dy=q[1]-p[1],len=Math.hypot(dx,dy)
      for(let l=17-d;l<len;l+=32){
        if(l<0)continue
        ctx.save();ctx.translate(p[0]+dx*l/len,p[1]+dy*l/len);ctx.rotate(Math.atan2(dy,dx))
        path([[-2,-2.35],[1,0],[-2,2.35]],null,'#ffffff',1.75,false);ctx.restore()
      }
      d=(d+len)%32
    }
    for(let l of (view.result?.legs||[])){
      const a=l.last,b=l.after
      if(!transit(a)||!transit(b)||a.b!==b.b||a.f===b.f)continue
      for(let n of [a,b])if(show(n))oval(...at(n),4.6,4.6,'white','#7149b0',2.4)
      if(l.points.length===1||!show(a))continue
      let end=b,i=l.index+1
      while(view.result.legs[i]?.points.length===1&&view.result.legs[i]?.after?.name===a.name)end=view.result.legs[i++].after
      const msg=view.shaft(a)+' · '+shortLevel(a.f)+' → '+shortLevel(end.f)
      const [x,y]=at(a)
      labels.push({x:x+(x<w/2?-1:1)*Math.min(w*.17,112),y:y+28,priority:.5,anchor:[x,y,'#7545ac'],html:'<span class="maplabel transit">'+view.icon(a.t==='stair'?'Stairs':'Lift')+view.esc(msg)+'</span>'})
    }
    // Door markers are drawn after the floor wash. Keep the actual route on
    // top of the courtyard paving, then indicate the indoor continuation.
    const access=(pt,description,icon,key,dx,dy)=>{
      const [x,y]=pt,col='#02255b'
      if(x<0||y<0||x>w||y>h)return
      oval(x,y,6,6,'#fff',col,1.6)
      oval(x,y,2.5,2.5,col)
      const tag=key?'button':'span',attrs=key?' data-action="room" data-i="'+key.i+'"':''
      labels.push({x:x+dx,y:y+dy,priority:.44,anchor:[x,y,col],html:'<'+tag+' class="maplabel via-pin'+(key?'':' passive')+'"'+attrs+'>'+view.icon(icon)+'<span>'+view.esc(description)+'</span></'+tag+'>'})
    }
    if(active){
      let door=seq.find(q=>q.name==='C ENTRANCE')
      if(door&&show(door)&&door!==view.from&&door!==view.to){
        access(at(door),view.t('clockTag'),'DoorOpen',door,-Math.min(112,w*.2),w>540?24:34)
      }
      for(let leg of view.result.legs){
        if(!leg.after||leg.last.b===leg.after.b||!show(leg.last))continue
        const above=isBridge(leg.last)
        if(above||isPlazaDoor(leg.last)){
          const a=at(leg.last),b=at(leg.after)
          const pivot=above?[(a[0]+b[0])/2,(a[1]+b[1])/2]:project(-26,10,full?2:.8)
          access(pivot,view.t(above?'bridgeTag':'plazaTag'),above?'Signpost':'Footprints',null,-12,above?-25:44)
        }
      }
    }

    if(view.stepNode&&show(view.stepNode)){
      const p=at(view.stepNode)
      oval(...p,15,15,'#02255b30');oval(...p,7,7,'#02255b','white',2.6)
    }
    for(const [type,q] of [['from',view.from],['to',view.to]]){
      if(!q||!show(q))continue
      let [x,y]=at(q)
      if(full&&q.b==='Gate'&&!active)[x,y]=project(0,-55,.45)
      else if(full&&!active&&view.from?.b!==view.to?.b&&!isThreshold(q)&&q.name!=='PLAZA')[x,y]=center(blocks[q.b],{A:30,B:19,C:26}[q.b])
      const color=type==='from'?'#02255b':'#d64a31'
      let y1=(type==='to'&&view.from?.b===q.b||q.b==='Gate')?y+(w>550?54:41):y-18
      if(y1>h-12)y1=y-18
      if(y1<52)y1=y+63
      oval(x,y,10,10,color+'33');oval(x,y,5.5,5.5,color,'white',2.5)
      label(q.b,[x,y1],q,type,color,[x,y,color])
    }
  }
  function fit(){
    let mobile=w<=560,split=h<505&&!!view.path
    let top=split?(mobile?48:58):mobile?54:72,bottom=split?(mobile?39:47):mobile?65:85
    let pad=mobile?10:Math.max(21,w*.031)
    let skip=mobile?25:32
    let availableX=w-2*pad-skip,availableY=Math.max(100,h-top-bottom)
    let theta=view.mode==='2D'?0:turn;c=Math.cos(theta);s=Math.sin(theta)
    k=view.mode==='2D'?1:Math.max(.41,Math.min(view.path ? .62:.55,.8*availableY/availableX))
    if(view.floor!=='all'&&view.mode==='3D')k=Math.min(.83,k+.12)
    v=Math.sqrt(1-k*k)
    scale=1;ox=oy=0
    const cloud=lot.map(q=>[...q,0])
    for(let b of ['A','B','C'])cloud.push(...boxPts(blocks[b],view.floor==='all'?{A:32,B:23,C:30}[b]:2))
    const pts=points(cloud),x=pts.map(p=>p[0]),y=pts.map(p=>p[1])
    const left=Math.min(...x),right=Math.max(...x),up=Math.min(...y),down=Math.max(...y)
    scale=Math.min(availableX/(right-left),availableY/(down-up))*zoom
    ox=w/2-skip*.25-(right+left)*scale/2+pan[0]
    oy=(h+top-bottom)/2-(up+down)*scale/2+pan[1]
    if(focus){
      let p=project(...focus);ox+=w/2-p[0]+pan[0]
      oy+=(h+top-bottom)/2-p[1]+pan[1]
    }
  }
  function ratio(){return Math.min(window.devicePixelRatio||1,2)}
  function paint(){
    frame=null
    if(!view)return
    w=canvas.clientWidth;h=canvas.clientHeight
    if(!w||!h)return
    const d=ratio()
    if(canvas.width!==Math.round(w*d)||canvas.height!==Math.round(h*d)){
      canvas.width=Math.round(w*d);canvas.height=Math.round(h*d)
    }
    ctx.setTransform(d,0,0,d,0,0);ctx.clearRect(0,0,w,h)
    ctx.lineJoin='round';ctx.lineCap='round'
    if(view.tour>=0)visitorCamera();else fit();hits=[];labels=[]
    land()
    if(view.tour>=0){model();markerBox.innerHTML='';lastSig='';return}
    if(view.floor==='all')model()
    else plan()
    route()
    labels.sort((a,b)=>a.priority-b.priority)
    const markup=labels.map(l=>l.html).join('')
    if(markup!==lastSig){markerBox.innerHTML=markup;lastSig=markup}
    let items=[...markerBox.children]
    const dims=items.map(el=>[el.offsetWidth,el.offsetHeight])
    const used=[],obstacles=[]
    if(view.path)for(let n of view.path){
      if(view.floor!=='all'&&view.floor!==n.f)continue
      let xy=project(...coords(n,view.floor==='all'))
      obstacles.push(xy)
    }
    // Leave the clock tower and the Plaza door clear on the gate-facing map.
    if(!view.path&&view.mode==='3D'&&view.floor==='all'&&c>.72&&w>500){
      for(const z of [3,8,16,23])obstacles.push(project(0,20,z))
      obstacles.push(project(-22,14,4))
    }
    // Prefer open space for each label. Keep walkable lines, zoom controls and
    // previous labels clear. A callout follows any displaced endpoint.
    items.forEach((el,i)=>{
      const {x:x0,y:y0,priority,anchor}=labels[i],[width,height]=dims[i]
      const dx=width/2+4,maxX=w-dx
      let score=Infinity,x=x0,y=y0
      const minTop=window.innerWidth<=830?53:76
      const maxH=h-8
      const evaluate=(X,Y)=>{
        X=Math.max(dx,Math.min(maxX,X))
        const top=(X-dx<164||X+dx>w-176)?minTop:6
        Y=Math.min(maxH,Math.max(top+height,Y))
        let loss=Math.hypot(X-x0,Y-y0)
        if(loss>=score)return
        if(X+dx>w-(w<600?48:65)&&Y>h-(w<600?165:225))loss+=260
        if(used.some(([A,B,W,H])=>Math.abs(X-A)<(W+width)*.5+4&&Y>B-H-6&&B>Y-height-6))return
        for(const [a,b] of obstacles){
          if(Math.abs(a-X)<dx+2&&b>Y-height-5&&b<Y+7)loss+=46
        }
        if(loss<score){score=loss;x=X;y=Y}
      }
      evaluate(x0,y0)
      if(score!==0&&priority<=1){
        for(const a of [0,1,-1,2,-2,3,-3])for(const b of [0,1,-1,2,-2]){
          evaluate(x0+b*(width*.62+6),y0+a*(height+7))
        }
      }
      let hide=score===Infinity
      el.classList.toggle('leader',!!anchor)
      if(!hide){
        used.push([x,y,width,height])
        if(anchor){
          const [a,b,col]=anchor,tx=Math.max(x-width*.4,Math.min(x+width*.4,a)),ty=Math.max(y-height,Math.min(y,b))
          const dx=tx-a,dy=ty-b,d=Math.hypot(dx,dy)
          if(d>6){
            const src=[a+dx*6/d,b+dy*6/d]
            path([src,[tx,ty]],null,'#ffffffcf',3.2,false)
            path([src,[tx,ty]],null,col,1.55,false)
          }
        }
      }
      el.style.visibility=hide?'hidden':'visible';el.style.left=x+'px';el.style.top=y+'px'
    })
  }
  function draw(){if(!frame)frame=requestAnimationFrame(paint)}
  let focus=null
  function reset(){turn=initial;focus=null;pan=[0,0];zoom=1;draw()}
  function centerOn(pt,z=2.4){focus=pt;zoom=z;pan=[0,0];draw()}
  function changeZoom(amount,x=w/2,y=h/2){
    if(view?.tour>=0)return
    let old=zoom;zoom=Math.max(.63,Math.min(7,zoom*amount))
    const nz=zoom/old
    pan[0]=(pan[0]-(x-w/2))*nz+(x-w/2);pan[1]=(pan[1]-(y-h/2))*nz+(y-h/2)
    clamp();draw()
  }
  function clamp(){pan=pan.map((q,i)=>Math.max(-[w,h][i]*zoom*.59,Math.min([w,h][i]*zoom*.59,q)))}
  const rotate=()=>{turn+=Math.PI/2;draw()}
  function inside(x,y,P){
    if(typeof P[0]==='number')return Math.hypot(x-P[0],y-P[1])<P[2]
    let is=false
    for(let i=0,j=P.length-1;i<P.length;j=i++) {
      let a=P[i],b=P[j];if((a[1]>y)!=(b[1]>y)&&x<(b[0]-a[0])*(y-a[1])/(b[1]-a[1])+a[0])is=!is
    }
    return is
  }
  let pointers=new Map(),moved=false,travel=0
  const local=e=>{let rect=canvas.getBoundingClientRect();return [e.clientX-rect.left,e.clientY-rect.top]}
  const gap=()=>{let [a,b]=[...pointers.values()];return Math.hypot(a[0]-b[0],a[1]-b[1])}
  canvas.onpointerdown=e=>{
    if(view.tour>=0)return
    if(!pointers.size){moved=false;travel=0}
    canvas.setPointerCapture(e.pointerId);pointers.set(e.pointerId,local(e))
  }
  canvas.onpointermove=e=>{
    if(view.tour>=0)return
    const prev=pointers.get(e.pointerId),[x,y]=local(e)
    if(!prev){canvas.style.cursor=hits?.some(([p])=>inside(x,y,p))?'pointer':'grab';return}
    if(pointers.size>=2){
      moved=true;const old=gap();pointers.set(e.pointerId,[x,y]);if(old>5)changeZoom(gap()/old);return
    }
    const dx=x-prev[0],dy=y-prev[1];pointers.set(e.pointerId,[x,y]);travel+=Math.hypot(dx,dy)
    if(travel<4)return
    moved=true;canvas.style.cursor='grabbing'
    if(view.mode==='3D'&&zoom<=1.05&&!e.shiftKey)turn+=dx*.009
    else {pan[0]+=dx;pan[1]+=dy;clamp()}
    draw()
  }
  canvas.onpointercancel=e=>{pointers.delete(e.pointerId);moved=true}
  canvas.onpointerup=e=>{
    pointers.delete(e.pointerId);canvas.style.cursor='grab'
    if(moved||!view||view.tour>=0)return
    let [x,y]=local(e),pair=[...hits].reverse().find(([p])=>inside(x,y,p))
    view.pick(pair?.[1])
  }
  canvas.addEventListener('wheel',e=>{e.preventDefault();changeZoom(Math.exp(-Math.max(-150,Math.min(150,e.deltaY))*.002),...local(e))},{passive:false})
  canvas.onkeydown=e=>{
    if(view.tour>=0)return
    if(e.key==='+'||e.key==='=')changeZoom(1.25)
    else if(e.key==='-')changeZoom(.8)
    else if(e.key==='Home')reset()
    else if(e.key==='r'&&view.mode==='3D')rotate()
    else if(e.key.startsWith('Arrow')){
      const keys={ArrowUp:[0,32],ArrowDown:[0,-32],ArrowLeft:[32,0],ArrowRight:[-32,0]}
      pan=pan.map((p,i)=>p+keys[e.key][i]);clamp();draw()
    }else return
    e.preventDefault()
  }
  new ResizeObserver(draw).observe(canvas)
  document.fonts.ready.then(draw)
  return {set(data){view=data;draw()},zoom:changeZoom,reset,rotate,centerOn}
})()
"""


APP_JS = r"""'use strict'
const $=s=>document.querySelector(s)
const panels=$('#panel'), popup=$('#popup'), modal=$('#modal'), sheet=$('#sheet')
const mobile=()=>matchMedia('(max-width:830px)').matches
const esc=q=>String(q??'').replace(/[&<>"']/g,ch=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'})[ch])
const icon=k=>'<svg aria-hidden="true" viewBox="0 0 24 24">'+(glyphs[k]||glyphs.MapPin)+'</svg>'
const translations=['English','中文','Français','한국어']
const t=(key,...args)=>(copyText[key]?.[lang]??key).replace(/\{(\d+)\}/g,(_,i)=>args[i]??'')
const text=(q)=>poi[q.name]?.[lang===3?6:lang]||q.name
const building=b=>b==='Gate'?t('gate'):t('bld',b)
const floor=f=>f==='all'?t('allf'):f==='lowerLevel'?t('lowerLevel'):t('level',f.slice(5))
const subtitle=q=>q.b==='Gate'?t('level',1):building(q.b)+' · '+floor(q.f)
const nameField=q=>q?text(q)+(q.name==='CAFETERIA'?' · '+floor(q.f):''):''
const storage={
  get(k,d){try{return JSON.parse(localStorage.getItem('scis-map-v1/'+k)??'null')??d}catch{return d}},
  set(k,v){try{localStorage.setItem('scis-map-v1/'+k,JSON.stringify(v));return true}catch{return false}}
}
let lang=Number(storage.get('language',0))
if(![0,1,2,3].includes(lang))lang=0
const saved=new Set([storage.get('saved',[])].flat().filter(s=>typeof s==='string').map(s=>s.replace('CANTEEN','CAFETERIA')))
const ui={tour:-1,leg:-1,plan:null,fullPlan:false,page:'map',mode:'3D',floor:'all',from:null,to:null,lift:false,closed:false,search:'',building:'all',filter:'all',active:null,result:null,step:-1}
let graph,nodes=[],rooms=[],floors=[],gate,steps=[],toastId,focused=null,choices=[],cursor=-1,returnTo='to'
const colors=[['#02255b','#e1ebfa'],['#3868bf','#e9f0ff'],['#c4690b','#fff0db'],['#8050bd','#f2ebfc'],['#cf495d','#ffe9ec']]
const kids=['LOWER SCHOOL LIBRATY','CAFETERIA','THEATER','SCHOOL CLINIC','US Gym','WELCOMECENTER']
const acts=(a,label,content,cls='icon',extra='')=>'<button type="button" aria-label="'+esc(label)+'" title="'+esc(label)+'" class="'+cls+'" data-action="'+a+'" '+extra+'>'+content+'</button>'
const ib=(a,label,key,cls,extra)=>acts(a,label,icon(key),cls,extra)
const option=(k,v,chosen)=>'<option value="'+esc(k)+'" '+(k===chosen?'selected':'')+'>'+esc(v)+'</option>'
const optionList=(arr,value,show)=>arr.map(k=>option(k,show(k),value)).join('')
const toggle=(action,label,state)=>'<button type="button" class="switchline" data-action="'+action+'" role="switch" aria-checked="'+state+'">'+(action==='lift'?icon('Accessibility'):icon('RouteOff'))+'<span>'+label+'</span><span class="switch"></span></button>'
const picker=(id,label,active,items,cls='',symbol='')=>'<label class="picker '+cls+'">'+(symbol?icon(symbol):'')+'<span>'+esc(active)+'</span>'+icon('ChevronDown')+'<select aria-label="'+esc(label)+'" id="'+id+'">'+items+'</select></label>'
const sorted=(a,b)=>text(a).localeCompare(text(b),['en','zh','fr','ko'][lang],{numeric:true})||floors.indexOf(a.f)-floors.indexOf(b.f)
const fit=(p='normal')=>{if(p==='compact')panels.scrollTop=0;sheet.classList.toggle('open',p==='open');sheet.classList.toggle('compact',p==='compact');$('#handle').setAttribute('aria-label',t(p==='open'?'collapse':'expand'));$('#handle').setAttribute('aria-expanded',String(p==='open'))}
function toast(msg){clearTimeout(toastId);$('#toast').textContent=msg;$('#toast').classList.add('show');toastId=setTimeout(()=>$('#toast').classList.remove('show'),3300)}
function header(){
  document.documentElement.lang=['en','zh-CN','fr','ko'][lang]
  $('#header').innerHTML='<button class="brand" data-action="home"><img src="'+(document.querySelector('link[rel=icon]')?.href||"logo.svg")+'" alt=""><b>SCIS</b><i></i><span><span>'+t('nav')+'</span><small>'+t('campus')+'</small></span></button>'+
    '<nav>'+[['map','Map'],['dir','BookOpen'],['saved','Bookmark']].map(([k,ic])=>acts(k,t(k),icon(ic)+t(k),ui.page===k?'on':'',ui.page===k?'aria-current="page"':'')).join('')+'</nav>'+
    '<div class="tools row"><label class="lang">'+icon('Globe')+'<span>'+translations[lang]+'</span>'+icon('ChevronDown')+'<select id="language" aria-label="'+t('language')+'">'+translations.map((t,i)=>option(i,t,lang)).join('')+'</select></label><i></i>'+ib('help',t('help'),'CircleHelp')+'</div>'
}
const landmarks=[['tourC','underClock'],['tourPlaza','hintPlaza'],['tourA','hintA'],['tourSide','hintSide'],['tourB','hintB']]
function tour(index){
  ui.tour=index
  popup.hidden=true
  CampusView.reset()
  if(mobile())fit(index<0?'normal':'compact')
  updateMap()
}
function toolbar(){
  $('#toolbar').innerHTML=picker('floor',t('floor'),floor(ui.floor),optionList(['all',...floors],ui.floor,floor),'control','Layers')+
  '<div class="toggle">'+['2D','3D'].map(m=>acts('mode',m,icon(m==='3D'?'Box':'Map')+m,ui.mode===m?'on':'','data-mode="'+m+'" aria-pressed="'+(ui.mode===m)+'"')).join('')+'</div>'
  $('#maptools').innerHTML=(ui.mode==='3D'?'<div class="tower rotate">'+ib('rotate',t('rotate'),'Rotate3D','tool')+'</div>':'')+
  '<div class="tower">'+ib('plus',t('plus'),'Plus','tool')+'<hr>'+ib('minus',t('minus'),'Minus','tool')+'</div><div class="tower">'+ib('reset',t('reset'),'Scan','tool')+'</div>'
  $('#guidance').innerHTML=(ui.floor!=='all'?acts('allfloor',ui.result?t('fitRoute'):t('allf'),icon('Layers')+(ui.result?t('fitRoute'):t('allf')),'outline'):'<div class="note">'+icon('Hand')+t(ui.mode==='3D'?'motion':'pan')+'<span>·</span>'+t('scroll')+'</div>')
  if(ui.result&&!ui.plan&&ui.leg<0){
    $('#guidance').innerHTML=acts('reveal',t('floorPlan'),icon('Layers')+t('floorPlan'),'outline')
  }
  const visiting=ui.tour>=0
  $('#map').classList.toggle('touring',visiting)
  if(visiting){
    const [which,hint]=landmarks[ui.tour]
    $('#guidance').innerHTML='<div class="tourcard" aria-live="polite"><div class="spread"><strong><em>'+t('entrances')+' · '+(ui.tour+1)+' / '+landmarks.length+'</em>'+t(which)+'</strong>'+ib('tour-back',t('previous'),'ChevronRight','icon back')+ib('tour-next',t('next'),'ChevronRight')+ib('tour-close',t('close'),'X')+'</div><p>'+t(hint)+'</p></div>'
  }else if(!ui.plan&&!ui.result&&ui.floor==='all'&&ui.page==='map'){
    $('#guidance').insertAdjacentHTML('afterbegin',acts('tour',t('entrances'),icon('DoorOpen')+t('entrances'),'outline entrances'))
  }
  $('#map').setAttribute('aria-label',t('nav'));$('#model').setAttribute('aria-label',t('mapHelp'))
}
function mark(q){
  const spec=poi[q.name], choice=spec?.[4]??({A:0,B:1,C:2}[q.b]??0)
  return '<span class="mark" style="--dye:'+colors[choice][0]+';--wash:'+colors[choice][1]+'">'+icon(spec?.[3]||'DoorClosed')+'</span>'
}
const bookmark=q=>ib('save',(saved.has(q.key)?t('remove'):t('save'))+' '+nameField(q),'Bookmark','icon'+(saved.has(q.key)?' saved':''),'data-i="'+q.i+'" aria-pressed="'+saved.has(q.key)+'"')
const detail=q=>'<span><strong>'+esc(text(q))+'</strong><small>'+esc(subtitle(q))+'</small></span>'
const row=(q,pick=false,idx=-1)=>'<div class="place" '+(pick?'id="opt'+idx+'" role="option" aria-selected="false"':'')+'><button type="button" class="placebtn" data-action="'+(pick?'choose':'select')+'" data-i="'+q.i+'" '+(pick?'tabindex="-1"':'')+'>'+mark(q)+detail(q)+'</button>'+(pick?'':bookmark(q))+'</div>'
const popular=()=>kids.map(n=>rooms.find(q=>q.name===n&&q.f!=='lowerLevel')).filter(Boolean)
function field(which){
  let start=which==='from',label=t(start?'start':'end'),q=ui[which]
  return '<div class="field"><span class="pin '+(start?'start':'end')+'">'+(start?'':icon('MapPin'))+'</span><label for="'+which+'"><span class="small">'+label+'</span><input id="'+which+'" type="text" role="combobox" aria-autocomplete="list" aria-controls="results" aria-expanded="false" autocomplete="off" spellcheck="false" placeholder="'+t('findroom')+'" value="'+esc(nameField(q))+'"></label>'+(q?ib('erase',t('clearField')+' · '+label,'X','icon erase','data-which="'+which+'"'):'')+'</div>'
}
function planner(){
  return '<div class="spread title"><h1>'+t('title')+'</h1><div class="row">'+ib('options',t('alt'),'SlidersHorizontal')+ib('clear',t('clear'),'RotateCcw')+'</div></div>'+
    '<div class="entry"><div class="fields">'+field('from')+field('to')+ib('swap',t('reverse'),'ArrowUpDown','icon','id="swap"')+'</div><div id="results" class="results" role="listbox" hidden></div></div>'+
    toggle('lift',t('elevator'),ui.lift)+(ui.closed?'<div class="alert">'+icon('Info')+t('blocked')+'</div>':'')+
    '<button class="primary" id="find" data-action="find">'+icon('Route')+t('find')+'</button>'+
    '<div class="spread sub"><h2>'+t('popular')+'</h2><button class="link" data-action="dir">'+t('all')+icon('ChevronRight')+'</button></div>'+
    '<div id="popular">'+popular().map(q=>row(q)).join('')+'</div>'
}
function normalize(q){return String(q).toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g,'').normalize('NFC').replace(/[^a-z0-9가-힣ㄱ-ㅎㅏ-ㅣ\u3400-\u9fff]+/g,' ').trim()}
function matches(q,term){
  const query=normalize(term)
  const info=normalize([q.name,...(poi[q.name]||[]).slice(0,3),poi[q.name]?.[5]||'',poi[q.name]?.[6]||'',q.b+'동',q.b,q.f,building(q.b),floor(q.f),'building '+q.b].join(' '))
  return query.split(/ +/).every(part=>info.includes(part))||info.replaceAll(' ','').includes(query.replaceAll(' ',''))
}
function rank(rooms,term){
  const s=normalize(term).replaceAll(' ','')
  const score=q=>[text(q),q.name].reduce((r,name)=>{let n=normalize(name).replaceAll(' ','');return Math.min(r,n===s?0:n.startsWith(s)?1:2)},2)
  return rooms.filter(q=>matches(q,term)).sort((a,b)=>score(a)-score(b)||sorted(a,b))
}
function optionItems(which,input=''){
  const box=$('#results'),el=$('#'+which)
  if(!box||!el)return
  const pinned=rooms.filter(q=>saved.has(q.key))
  choices=input.trim()?rank(rooms,input):[...new Set([gate,...pinned,...popular(),...rooms.slice().sort(sorted)])]
  cursor=-1;box.innerHTML=choices.map((q,i)=>row(q,true,i)).join('')||'<p class="small">'+t('nomatch')+'</p>'
  box.hidden=false;el.setAttribute('aria-expanded','true');el.removeAttribute('aria-activedescendant')
  box.style.top=(el.closest('.field').offsetTop+el.closest('.field').offsetHeight)+'px'
  box.scrollTop=0
}
function complete(which){
  let list=rank(rooms,$('#'+which).value),q=list[0]
  if(!q||!$('#'+which).value.trim()||list.filter(r=>text(q)===text(r)).length>1)return null
  return q
}
function hideChoices(){
  const box=$('#results')
  if(box)box.hidden=true
  if(focused&&$('#'+focused)){
    let el=$('#'+focused);el.value=nameField(ui[focused]);el.setAttribute('aria-expanded','false');el.removeAttribute('aria-activedescendant')
  }
  focused=null;cursor=-1;choices=[]
}
function directory(){
  let all=ui.page==='dir',b=ui.building
  return '<div class="spread title"><h1>'+t(ui.page)+'</h1>'+ib('map',t('back'),'X')+'</div>'+
    '<label class="search">'+icon('Search')+'<input id="query" type="search" value="'+esc(ui.search)+'" placeholder="'+t('search')+'" aria-label="'+t('search')+'" autocomplete="off"></label>'+
    (all?'<div class="filters row">'+picker('build-filter',t('allb'),b==='all'?t('allb'):building(b),optionList(['all',...Object.keys(graph.planes)],b,x=>x==='all'?t('allb'):building(x)))+picker('dir-floor',t('floor'),floor(ui.filter),optionList(['all',...(b==='all'?floors:Object.keys(graph.planes[b]))],ui.filter,floor))+'</div>':'')+'<div id="listing"></div>'
}
function lists(){
  const all=ui.page==='dir',items=rank(rooms.filter(q=>all?((ui.building==='all'||q.b===ui.building)&&(ui.filter==='all'||q.f===ui.filter)):saved.has(q.key)),ui.search)
  $('#listing').innerHTML='<div class="spread caption"><h2>'+t('labels')+' ('+items.length+')</h2><span class="small">'+(all?'':t('savedHere'))+'</span></div>'+
    (items.length?items.map(q=>row(q)).join(''):'<div class="empty">'+t(!all&&!saved.size?'empty':'nomatch')+'</div>'+(!all?'<button data-action="dir" class="primary">'+t('browse')+'</button>':''))
}
function setTarget(k,q){
  invalidate();hideChoices();ui[k]=q;ui.page='map';returnTo='to'
  if(ui.floor!=='all'&&q&&ui.floor!==q.f)ui.floor='all'
  CampusView.reset();fit();render()
}
function selectPlace(q){
  let dest=returnTo
  if(!ui.from&&ui.to)dest='from'
  if(q===ui[dest==='from'?'to':'from']){showPlace(q);fit('compact');return}
  setTarget(dest,q)
}
function invalidate(){
  ui.tour=-1
  ui.result=null;ui.step=-1;ui.leg=-1;ui.plan=null;ui.fullPlan=false;steps=[];popup.hidden=true
}
function directions(){
  let r=ui.result;steps=buildSteps(r)
  let stairs=steps.some(s=>s.key==='Stairs'),elev=steps.some(s=>s.key==='Lift')
  const chip=(i,k)=>'<span class="tag">'+icon(i)+t(k)+'</span>'
  const crossLeg=r.legs.find(l=>l.after&&l.after.b!==l.q.b&&l.q.b!=='Gate'&&l.after.b!=='Gate')
  const via=crossLeg?(isBridge(crossLeg.last)?'bridgeTag':isPlazaDoor(crossLeg.last)?'plazaTag':'across'):r.path.some(q=>q.name==='C ENTRANCE')&&r.path.some(q=>q.b==='Gate')?'clockTag':null
  const notice=k=>'<div class="alert">'+icon('TriangleAlert')+'<span>'+t(k)+'</span></div>'
  return '<div class="spread title result-title"><h1>'+t('directions')+'</h1>'+acts('expand',t('step'),icon('ChevronUp')+t('step'),'reopen')+ib('edit',t('change'),'X')+'</div>'+
    '<div class="itinerary"><h2>'+esc(nameField(ui.from))+' → '+esc(nameField(ui.to))+'</h2><p>'+esc(subtitle(ui.to))+'</p><div class="row">'+(stairs?chip('Stairs','stairs'):'')+(elev?chip('Lift','lift'):'')+(!stairs&&!elev&&!via?chip('Footprints','pathLevel'):'')+(via?chip(via==='clockTag'?'DoorOpen':'Footprints',via):'')+'</div>'+
    '<button class="primary guide-start" data-action="step" data-i="0">'+icon('Navigation')+t('startGuide')+'</button></div>'+
    (ui.lift&&stairs?notice('warning'):'')+(r.blocked?notice('blocked'):'')+(r.unavailable?notice('unavail'):'')+
    '<div class="spread caption"><h2>'+t('step')+'</h2><button class="link" data-action="edit">'+t('change')+'</button></div><p class="small">'+t('highlight')+'</p><div id="steps">'+
    steps.map((step,i)=>'<button type="button" data-action="step" data-i="'+i+'" class="step '+(ui.step===i?'on':'')+'"><span class="mark">'+icon(step.key)+'</span><span><strong>'+esc(step.title)+'</strong><small>'+esc(step.sub)+'</small></span></button>').join('')+'</div>'+
    '<div class="row result-actions"><button class="outline" data-action="swap">'+icon('ArrowUpDown')+t('reverse')+'</button><button class="primary" data-action="clear">'+t('new')+'</button></div>'
}
// On-device Dijkstra routing. Costs include the original penalty for a floor
// change and are not distances. Only the external doors and the 3F bridge link
// different buildings. The optional elevator substitution applies only in B.
function shortestTree(start,lift,closed){
  const parent=Array(nodes.length).fill(-1),cost=Array(nodes.length).fill(Infinity)
  const queue=new Set([start])
  cost[start]=0
  const sooner=(a,b)=>cost[a]<cost[b]||cost[a]===cost[b]&&
      (nodes[a].rank<nodes[b].rank||nodes[a].rank===nodes[b].rank&&nodes[a].key<nodes[b].key)
  while(queue.size){
    let i=-1
    for(const id of queue)if(i<0||sooner(id,i))i=id
    queue.delete(i)
    const q=nodes[i]
    if(!lift&&q.t==='elevator'||lift&&q.b==='B'&&q.t==='stair'||closed&&isBridge(q))continue
    for(const [next,weight] of q.edges){
      const attempt=cost[i]+weight
      if(attempt>=cost[next])continue
      parent[next]=i
      cost[next]=attempt
      queue.add(next)
    }
  }
  return [parent,cost]
}
function pathFor(tree,start,end){
  const [parent,cost]=tree
  if(!Number.isFinite(cost[end]))return null
  const path=[]
  for(let i=end;i>=0&&path.length<=nodes.length;i=parent[i]){
    path.push(i)
    if(i===start)return {path:path.reverse(),cost:cost[end],blocked:ui.closed}
  }
  return null
}
function connectMap(records){
  const list=records.map((q,i)=>({...q,i}))
  const indices=new Map(list.map(q=>[q.key,q.i]))
  for(const q of list)q.edges=Object.entries(q.links).map(([key,weight])=>[indices.get(key),weight])
  return list
}
function received(r){
  if(!r||r.error||!Array.isArray(r.path)||r.path[0]!==ui.from.i||r.path.at(-1)!==ui.to.i){
    render();toast(t('noRoute'));return
  }
  const path=r.path.map(i=>nodes[i])
  ui.result={...r,path,legs:asLegs(path)}
  ui.leg=ui.result.legs.findLastIndex(l=>l.q.b!=='Gate')
  ui.fullPlan=false;ui.plan=null;ui.page='map';ui.step=-1;ui.floor='all'
  CampusView.reset();fit(mobile()?'compact':'normal');render()
}
function findRoute(){
  if(focused&&$('#'+focused).value!==nameField(ui[focused])){
    let q=complete(focused)
    if(q)ui[focused]=q
    else{toast(t('missing'));return}
  }
  hideChoices()
  if(!ui.from||!ui.to){$('#'+(!ui.from?'from':'to')).focus();return}
  if(ui.from===ui.to){toast(t('different'));$('#to').focus();return}
  const tree=shortestTree(ui.from.i,ui.lift,ui.closed)
  received(pathFor(tree,ui.from.i,ui.to.i))
}
function showDialog(which){
  const options=which==='options'
  const txt=(s)=>'<p>'+t(s)+'</p>',head=k=>'<h3>'+t(k)+'</h3>'
  modal.innerHTML='<div class="spread"><h2>'+t(options?'alt':'help')+'</h2>'+ib('close',t('close'),'X')+'</div>'+
  (options?toggle('lift',t('elevator'),ui.lift)+txt('rule')+toggle('avoid',t('avoid'),ui.closed)+txt('preview'):
   head('title')+txt('usage')+txt('mapHelp')+head('elevator')+txt('rule')+head('data')+txt('notePlan')+txt('note')+
   txt('aboutPreview')+'<p><a target="_blank" rel="noopener noreferrer" href="https://maps.app.goo.gl/2cq2XVDDU6D6Qiet8">'+t('view360')+'</a></p>'+
   '<p><a target="_blank" rel="noopener noreferrer" href="https://scis-campus-navigation-ufguztqdqytt9jbaudhepn.streamlit.app/">'+t('original')+'</a></p>')+
  '<button class="primary" data-action="close">'+t('ok')+'</button>'
  if(!modal.open)modal.showModal()
}
function showPlace(q){
  if(!q){popup.hidden=true;return}
  if(typeof q==='string'){showBuilding(q);return}
  popup.innerHTML='<div class="detail">'+mark(q)+'<div>'+detail(q)+'</div>'+bookmark(q)+ib('dismiss',t('close'),'X')+'</div>'+
    '<button class="primary" data-action="dest" data-i="'+q.i+'">'+icon('MapPin')+t('placeTo')+'</button>'+
    '<div class="spread">'+acts('origin',t('placeFrom'),t('placeFrom'),'link','data-i="'+q.i+'"')+acts('floor-room',t('floorView'),t('floorView'),'link','data-i="'+q.i+'"')+'</div>'
  popup.hidden=false
}
function showBuilding(b){
  if(b==='Gate'){showPlace(gate);return}
  popup.innerHTML='<div class="spread"><h2>'+building(b)+'</h2>'+ib('dismiss',t('close'),'X')+'</div><span class="small">'+t('choices')+'</span>'+
  Object.keys(graph.planes[b]).map(f=>'<button class="choice" data-action="level" data-b="'+b+'" data-f="'+f+'">'+icon('Layers')+'<span>'+floor(f)+'</span><small>'+rooms.filter(q=>q.b===b&&q.f===f).length+'</small>'+icon('ChevronRight')+'</button>').join('')+
  '<button class="primary" data-action="listbuilding" data-b="'+b+'">'+t('browse')+'</button>';popup.hidden=false
}
function updateMap(){
  if(ui.result)steps=buildSteps(ui.result)
  toolbar()
  Atlas.update()
  CampusView.set({...ui,nodes,planes:graph.planes,path:ui.result?.path,pick:showPlace,name:text,building,esc,icon,t,shortPlace,shaft,stepNode:steps[ui.step]?.q})
}
function render(keep=false){
  let scroll=keep?panels.scrollTop:0
  popup.hidden=true;hideChoices();header()
  panels.innerHTML=ui.page!=='map'?directory():ui.result?directions():planner()
  if(ui.page!=='map')lists()
  panels.scrollTop=scroll
  updateMap()
}
function page(p,b='all'){
  ui.tour=-1;CampusView.reset()
  if(p==='map'){fit(ui.result&&mobile()?'compact':'normal');ui.page=p}
  else{fit('open');ui.page=p;ui.search='';ui.building=b;ui.filter='all'}
  render()
}
function level(f,q,b){
  ui.tour=-1
  ui.floor=f;popup.hidden=true;CampusView.reset()
  ui.plan=null;ui.fullPlan=false
  if(f==='all'){
    ui.leg=ui.result?ui.result.legs.findLastIndex(l=>l.q.b!=='Gate'):-1
  }else{
    const key=q?.b||b
    ui.leg=ui.result?.legs.findLastIndex(l=>l.q.f===f&&l.q.b!=='Gate'&&(!key||l.q.b===key))??-1
    if(ui.leg===-1&&key&&key!=='Gate')ui.plan={b:key,f,q}
  }
  if((q||b)&&mobile())fit('compact')
  updateMap()
}
function save(q){
  const removing=saved.has(q.key)
  if(removing)saved.delete(q.key);else saved.add(q.key)
  const stored=storage.set('saved',[...saved])
  toast(t(removing?'removed':stored?'add':'session'))
  if(ui.page==='saved')lists()
  document.querySelectorAll('[data-action="save"][data-i="'+q.i+'"]').forEach(btn=>{btn.classList.toggle('saved',!removing);btn.setAttribute('aria-pressed',String(!removing));btn.title=t(removing?'save':'remove')+' '+nameField(q);btn.setAttribute('aria-label',btn.title)})
}
function resetRoute(home){
  invalidate();ui.from=home?gate:null;ui.to=null;ui.floor='all';ui.page='map';if(home){ui.lift=false;ui.closed=false;ui.mode='3D'}
  fit();CampusView.reset();render()
}
function handleButton(el){
  let {action:a,i,which,mode,b,f}=el.dataset,q=nodes[Number(i)]
  if(a!=='choose'&&a!=='find')hideChoices()
  switch(a){
    case 'tour':tour(0);break
    case 'tour-back':case 'tour-next':tour((ui.tour+(a==='tour-back'?-1:1)+landmarks.length)%landmarks.length);document.querySelector('#guidance [data-action='+a+']')?.focus({preventScroll:true});break
    case 'tour-close':tour(-1);break
    case 'threshold':toast(viaLabel(q));break
    case 'expand':if(ui.tour>=0){tour(-1);break}fit(sheet.classList.contains('open')?'compact':ui.result?'open':sheet.classList.contains('compact')?'normal':'open');break
    case 'map':case 'dir':case 'saved':page(a);break
    case 'home':resetRoute(true);break
    case 'clear':resetRoute(false);break
    case 'erase':setTarget(which,null);$('#'+which).focus();break
    case 'choose':if(focused){let k=focused;setTarget(k,q);if(!ui[k==='from'?'to':'from'])$('#'+(k==='from'?'to':'from')).focus()}break
    case 'select':selectPlace(q);break
    case 'save':save(q);break
    case 'find':findRoute();break
    case 'swap':{let redo=!!ui.result;invalidate();[ui.from,ui.to]=[ui.to,ui.from];render();if(redo)findRoute();break}
    case 'edit':invalidate();level('all');fit();render();break
    case 'lift':case 'avoid':{
      let key=a==='lift'?'lift':'closed';ui[key]=!ui[key];invalidate();render(true)
      if(modal.open){showDialog('options');modal.querySelector('[data-action="'+a+'"]').focus()}
      else document.querySelector('[data-action="lift"]').focus({preventScroll:true})
      break
    }
    case 'options':case 'help':showDialog(a);break
    case 'close':modal.close();break
    case 'dismiss':popup.hidden=true;break
    case 'mode':ui.mode=mode;popup.hidden=true;CampusView.reset();updateMap();break
    case 'plus':case 'minus':CampusView.zoom(a==='plus'?1.32:1/1.32);break
    case 'rotate':CampusView.rotate();break
    case 'reset':case 'allfloor':ui.step=-1;level('all');document.querySelectorAll('.step.on').forEach(s=>s.classList.remove('on'));break
    case 'room':showPlace(q);break
    case 'transit':toast(shaft(q)+' · '+subtitle(q));break
    case 'building':showBuilding(b);break
    case 'level':ui.step=-1;level(f,null,b);break
    case 'listbuilding':page('dir',b);break
    case 'floor-room':ui.step=-1;level(q.f,q);break
    case 'origin':case 'dest':setTarget(a==='origin'?'from':'to',q);break
    case 'reveal':ui.step=-1;level('all');break
    case 'hide-plan':ui.step=-1;ui.leg=-1;ui.plan=null;ui.fullPlan=false;popup.hidden=true;render(true);break
    case 'grow-plan':ui.fullPlan=!ui.fullPlan;popup.hidden=true;updateMap();break
    case 'leg':ui.leg=Number(i);ui.step=-1;ui.plan=null;ui.floor='all';popup.hidden=true;CampusView.reset();render(true);break
    case 'browse-plan':level(f,null,b);break
    case 'finish':ui.step=-1;level('all');fit(mobile()?'compact':'normal');render();break
    case 'step':case 'previous':case 'next':{
      ui.step=a==='step'?Number(i):Math.max(0, Math.min(steps.length-1,ui.step+(a==='next'?1:-1)))
      const n=steps[ui.step].q
      document.querySelectorAll('.step').forEach(btn=>btn.classList.toggle('on',Number(btn.dataset.i)===ui.step))
      if(mobile()){panels.scrollTop=0;fit('compact')}
      else $('.step.on')?.scrollIntoView({block:'nearest'})
      ui.floor='all';ui.plan=null;ui.leg=steps[ui.step].leg
      if(n.b==='Gate')ui.fullPlan=false
      popup.hidden=true;CampusView.reset();updateMap();break
    }
  }
}
document.addEventListener('click',e=>{
  let btn=e.target.closest('[data-action]')
  if(btn){handleButton(btn);return}
  if(e.target===modal){let r=modal.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)modal.close()}
  if(!e.target.closest('.entry'))hideChoices()
})
document.addEventListener('change',e=>{
  const el=e.target
  if(el.id==='language'){lang=Number(el.value);storage.set('language',lang);render(true)}
  if(el.id==='select-stop')handleButton({dataset:{action:'leg',i:el.value}})
  if(el.id==='floor'){ui.step=-1;level(el.value);document.querySelectorAll('.step.on').forEach(s=>s.classList.remove('on'))}
  if(el.id==='build-filter'){ui.building=el.value;ui.filter='all';render()}
  if(el.id==='dir-floor'){ui.filter=el.value;lists()}
})
document.addEventListener('focusin',e=>{
  let el=e.target
  if(['from','to'].includes(el.id)){
    if(ui.tour>=0)tour(-1)
    hideChoices();focused=el.id;returnTo=el.id
    if(mobile()){fit('open');panels.scrollTop=0}
    el.select();optionItems(el.id)
  }else if(!el.closest('.entry')&&!el.closest('#find'))hideChoices()
})
document.addEventListener('input',e=>{
  let el=e.target
  if(el.id==='query'){ui.search=el.value;lists()}
  else if(['from','to'].includes(el.id)){focused=el.id;optionItems(el.id,el.value)}
})
document.addEventListener('keydown',e=>{
  if(e.key==='Escape'){
    if(ui.tour>=0&&!modal.open){tour(-1)}else if(focused){hideChoices();e.target.blur()}
    else if(!popup.hidden)popup.hidden=true
    else if(!modal.open&&ui.fullPlan){ui.fullPlan=false;updateMap()}
    else if(!modal.open&&ui.page!=='map')page('map')
    return
  }
  if(!focused||e.target.id!==focused||e.isComposing)return
  if(e.key==='ArrowDown'||e.key==='ArrowUp'){
    e.preventDefault();if(!choices.length)return
    cursor=(cursor+(e.key==='ArrowDown'?1:cursor<0?0:-1)+choices.length)%choices.length
    document.querySelectorAll('#results .place').forEach((el,i)=>{el.classList.toggle('active',cursor===i);el.setAttribute('aria-selected',cursor===i)})
    $('#opt'+cursor).scrollIntoView({block:'nearest'});e.target.setAttribute('aria-activedescendant','opt'+cursor)
  }else if(e.key==='Enter'){
    e.preventDefault()
    let choice=cursor>=0?choices[cursor]:complete(focused)
    if(choice)handleButton({dataset:{action:'choose',i:choice.i}})
    else toast(t('missing'))
  }else if(e.key==='Tab'){
    let which=focused,q=complete(which)
    if(q&&e.target.value!==nameField(ui[which])){ui[which]=q;invalidate();updateMap()}
    hideChoices()
  }
})
let touchY=0,suppress=false
$('#handle').onpointerdown=e=>{touchY=e.clientY;suppress=false;e.currentTarget.setPointerCapture(e.pointerId)}
$('#handle').onpointerup=e=>{let dy=e.clientY-touchY;if(Math.abs(dy)>15){suppress=true;fit(dy<0?'open':'compact')}}
$('#handle').onclick=e=>{if(suppress){suppress=false;e.stopPropagation()}}

$('#panel').addEventListener('pointerdown',e=>{if(mobile()&&sheet.classList.contains('compact')&&!e.target.closest('button'))fit()})
function boot(data){
  graph=data;nodes=connectMap(data.nodes)
  rooms=nodes.filter(q=>q.t==='classroom')
  floors=[...new Set(rooms.map(q=>q.f))].sort((a,b)=>(parseInt(a.slice(5))||0)-(parseInt(b.slice(5))||0))
  gate=rooms.find(q=>q.b==='Gate');ui.from=gate;fit();render()
}
boot(window.SCIS_MAP)
"""


# 6. LOCAL ICONS AND FONTS ------------------------------------------------
ICONS_JS = (
    '// Map and interface icons\nconst glyphs={"Route":"<circle cx=\\"6\\" cy=\\"19\\" r=\\"3\\"/><path d=\\"M9 1'
    '9h8.5a3.5 3.5 0 0 0 0-7h-11a3.5 3.5 0 0 1 0-7H15\\"/><circle cx=\\"18\\" cy=\\"5\\" r=\\"3\\"/>","Map":"<pa'
    'th d=\\"M14.106 5.553a2 2 0 0 0 1.788 0l3.659-1.83A1 1 0 0 1 21 4.619v12.764a1 1 0 0 1-.553.894l-4.55'
    '3 2.277a2 2 0 0 1-1.788 0l-4.212-2.106a2 2 0 0 0-1.788 0l-3.659 1.83A1 1 0 0 1 3 19.381V6.618a1 1 0 '
    '0 1 .553-.894l4.553-2.277a2 2 0 0 1 1.788 0z\\"/><path d=\\"M15 5.764v15\\"/><path d=\\"M9 3.236v15\\"/>"'
    ',"MapPin":"<path d=\\"M20 10c0 4.993-5.539 10.193-7.399 11.799a1 1 0 0 1-1.202 0C9.539 20.193 4 14.99'
    '3 4 10a8 8 0 0 1 16 0\\"/><circle cx=\\"12\\" cy=\\"10\\" r=\\"3\\"/>","MapPinned":"<path d=\\"M18 8c0 3.613'
    '-3.869 7.429-5.393 8.795a1 1 0 0 1-1.214 0C9.87 15.429 6 11.613 6 8a6 6 0 0 1 12 0\\"/><circle cx=\\"1'
    '2\\" cy=\\"8\\" r=\\"2\\"/><path d=\\"M8.714 14h-3.71a1 1 0 0 0-.948.683l-2.004 6A1 1 0 0 0 3 22h18a1 1 0 '
    '0 0 .948-1.316l-2-6a1 1 0 0 0-.949-.684h-3.712\\"/>","BookOpen":"<path d=\\"M12 7v14\\"/><path d=\\"M3 1'
    '8a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1h5a4 4 0 0 1 4 4 4 4 0 0 1 4-4h5a1 1 0 0 1 1 1v13a1 1 0 0 1-1 1h-6a3 '
    '3 0 0 0-3 3 3 3 0 0 0-3-3z\\"/>","Building2":"<path d=\\"M10 12h4\\"/><path d=\\"M10 8h4\\"/><path d=\\"M1'
    '4 21v-3a2 2 0 0 0-4 0v3\\"/><path d=\\"M6 10H4a2 2 0 0 0-2 2v7a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2V9a2 2 0 '
    '0 0-2-2h-2\\"/><path d=\\"M6 21V5a2 2 0 0 1 2-2h8a2 2 0 0 1 2 2v16\\"/>","Bookmark":"<path d=\\"M17 3a2 '
    '2 0 0 1 2 2v15a1 1 0 0 1-1.496.868l-4.512-2.578a2 2 0 0 0-1.984 0l-4.512 2.578A1 1 0 0 1 5 20V5a2 2 '
    '0 0 1 2-2z\\"/>","BookmarkCheck":"<path d=\\"M17 3a2 2 0 0 1 2 2v15a1 1 0 0 1-1.496.868l-4.512-2.578a2'
    ' 2 0 0 0-1.984 0l-4.512 2.578A1 1 0 0 1 5 20V5a2 2 0 0 1 2-2z\\"/><path d=\\"m9 10 2 2 4-4\\"/>","Globe'
    '":"<circle cx=\\"12\\" cy=\\"12\\" r=\\"10\\"/><path d=\\"M12 2a14.5 14.5 0 0 0 0 20 14.5 14.5 0 0 0 0-20\\"'
    '/><path d=\\"M2 12h20\\"/>","CircleHelp":"<circle cx=\\"12\\" cy=\\"12\\" r=\\"10\\"/><path d=\\"M9.09 9a3 3 '
    '0 0 1 5.83 1c0 2-3 3-3 3\\"/><path d=\\"M12 17h.01\\"/>","ChevronDown":"<path d=\\"m6 9 6 6 6-6\\"/>","Ch'
    'evronRight":"<path d=\\"m9 18 6-6-6-6\\"/>","RotateCcw":"<path d=\\"M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0'
    '-6.74 2.74L3 8\\"/><path d=\\"M3 3v5h5\\"/>","Rotate3D":"<path d=\\"M16.466 7.5C15.643 4.237 13.952 2 12'
    ' 2 9.239 2 7 6.477 7 12s2.239 10 5 10c.342 0 .677-.069 1-.2\\"/><path d=\\"m15.194 13.707 3.814 1.86-1'
    '.86 3.814\\"/><path d=\\"M19 15.57c-1.804.885-4.274 1.43-7 1.43-5.523 0-10-2.239-10-5s4.477-5 10-5c4.8'
    '38 0 8.873 1.718 9.8 4\\"/>","RotateCw":"<path d=\\"M21 12a9 9 0 1 1-9-9c2.52 0 4.93 1 6.74 2.74L21 8\\'
    '"/><path d=\\"M21 3v5h-5\\"/>","ArrowUpDown":"<path d=\\"m21 16-4 4-4-4\\"/><path d=\\"M17 20V4\\"/><path '
    'd=\\"m3 8 4-4 4 4\\"/><path d=\\"M7 4v16\\"/>","ArrowDownUp":"<path d=\\"m3 16 4 4 4-4\\"/><path d=\\"M7 20'
    'V4\\"/><path d=\\"m21 8-4-4-4 4\\"/><path d=\\"M17 4v16\\"/>","Repeat2":"<path d=\\"m2 9 3-3 3 3\\"/><path '
    'd=\\"M13 18H7a2 2 0 0 1-2-2V6\\"/><path d=\\"m22 15-3 3-3-3\\"/><path d=\\"M11 6h6a2 2 0 0 1 2 2v10\\"/>",'
    '"Accessibility":"<circle cx=\\"16\\" cy=\\"4\\" r=\\"1\\"/><path d=\\"m18 19 1-7-6 1\\"/><path d=\\"m5 8 3-3 '
    '5.5 3-2.36 3.5\\"/><path d=\\"M4.24 14.5a5 5 0 0 0 6.88 6\\"/><path d=\\"M13.76 17.5a5 5 0 0 0-6.88-6\\"/'
    '>","SlidersHorizontal":"<path d=\\"M10 5H3\\"/><path d=\\"M12 19H3\\"/><path d=\\"M14 3v4\\"/><path d=\\"M1'
    '6 17v4\\"/><path d=\\"M21 12h-9\\"/><path d=\\"M21 19h-5\\"/><path d=\\"M21 5h-7\\"/><path d=\\"M8 10v4\\"/><'
    'path d=\\"M8 12H3\\"/>","Search":"<path d=\\"m21 21-4.34-4.34\\"/><circle cx=\\"11\\" cy=\\"11\\" r=\\"8\\"/>"'
    ',"X":"<path d=\\"M18 6 6 18\\"/><path d=\\"m6 6 12 12\\"/>","Check":"<path d=\\"M20 6 9 17l-5-5\\"/>","Plu'
    's":"<path d=\\"M5 12h14\\"/><path d=\\"M12 5v14\\"/>","Minus":"<path d=\\"M5 12h14\\"/>","Maximize":"<path'
    ' d=\\"M8 3H5a2 2 0 0 0-2 2v3\\"/><path d=\\"M21 8V5a2 2 0 0 0-2-2h-3\\"/><path d=\\"M3 16v3a2 2 0 0 0 2 2'
    'h3\\"/><path d=\\"M16 21h3a2 2 0 0 0 2-2v-3\\"/>","Scan":"<path d=\\"M3 7V5a2 2 0 0 1 2-2h2\\"/><path d=\\'
    '"M17 3h2a2 2 0 0 1 2 2v2\\"/><path d=\\"M21 17v2a2 2 0 0 1-2 2h-2\\"/><path d=\\"M7 21H5a2 2 0 0 1-2-2v-'
    '2\\"/>","Box":"<path d=\\"M21 8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1'
    '.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16Z\\"/><path d=\\"m3.3 7 8.7 5 8.7-5\\"/><path d=\\"M12 22V12\\"/'
    '>","Layers":"<path d=\\"M12.83 2.18a2 2 0 0 0-1.66 0L2.6 6.08a1 1 0 0 0 0 1.83l8.58 3.91a2 2 0 0 0 1.'
    '66 0l8.58-3.9a1 1 0 0 0 0-1.83z\\"/><path d=\\"M2 12a1 1 0 0 0 .58.91l8.6 3.91a2 2 0 0 0 1.65 0l8.58-3'
    '.9A1 1 0 0 0 22 12\\"/><path d=\\"M2 17a1 1 0 0 0 .58.91l8.6 3.91a2 2 0 0 0 1.65 0l8.58-3.9A1 1 0 0 0 '
    '22 17\\"/>","Layers2":"<path d=\\"M13 13.74a2 2 0 0 1-2 0L2.5 8.87a1 1 0 0 1 0-1.74L11 2.26a2 2 0 0 1 '
    '2 0l8.5 4.87a1 1 0 0 1 0 1.74z\\"/><path d=\\"m20 14.285 1.5.845a1 1 0 0 1 0 1.74L13 21.74a2 2 0 0 1-2'
    ' 0l-8.5-4.87a1 1 0 0 1 0-1.74l1.5-.845\\"/>","Layers3":"<path d=\\"M12.83 2.18a2 2 0 0 0-1.66 0L2.6 6.'
    '08a1 1 0 0 0 0 1.83l8.58 3.91a2 2 0 0 0 1.66 0l8.58-3.9a1 1 0 0 0 0-1.83z\\"/><path d=\\"M2 12a1 1 0 0'
    ' 0 .58.91l8.6 3.91a2 2 0 0 0 1.65 0l8.58-3.9A1 1 0 0 0 22 12\\"/><path d=\\"M2 17a1 1 0 0 0 .58.91l8.6'
    ' 3.91a2 2 0 0 0 1.65 0l8.58-3.9A1 1 0 0 0 22 17\\"/>","SquareStack":"<path d=\\"M4 10c-1.1 0-2-.9-2-2V'
    '4c0-1.1.9-2 2-2h4c1.1 0 2 .9 2 2\\"/><path d=\\"M10 16c-1.1 0-2-.9-2-2v-4c0-1.1.9-2 2-2h4c1.1 0 2 .9 2'
    ' 2\\"/><rect width=\\"8\\" height=\\"8\\" x=\\"14\\" y=\\"14\\" rx=\\"2\\"/>","MousePointer2":"<path d=\\"M4.037'
    ' 4.688a.495.495 0 0 1 .651-.651l16 6.5a.5.5 0 0 1-.063.947l-6.124 1.58a2 2 0 0 0-1.438 1.435l-1.579 '
    '6.126a.5.5 0 0 1-.947.063z\\"/>","Hand":"<path d=\\"M18 11V6a2 2 0 0 0-2-2a2 2 0 0 0-2 2\\"/><path d=\\"'
    'M14 10V4a2 2 0 0 0-2-2a2 2 0 0 0-2 2v2\\"/><path d=\\"M10 10.5V6a2 2 0 0 0-2-2a2 2 0 0 0-2 2v8\\"/><pat'
    'h d=\\"M18 8a2 2 0 1 1 4 0v6a8 8 0 0 1-8 8h-2c-2.8 0-4.5-.86-5.99-2.34l-3.6-3.6a2 2 0 0 1 2.83-2.82L7'
    ' 15\\"/>","Utensils":"<path d=\\"M3 2v7c0 1.1.9 2 2 2h4a2 2 0 0 0 2-2V2\\"/><path d=\\"M7 2v20\\"/><path '
    'd=\\"M21 15V2a5 5 0 0 0-5 5v6c0 1.1.9 2 2 2h3Zm0 0v7\\"/>","Coffee":"<path d=\\"M10 2v2\\"/><path d=\\"M1'
    '4 2v2\\"/><path d=\\"M16 8a1 1 0 0 1 1 1v8a4 4 0 0 1-4 4H7a4 4 0 0 1-4-4V9a1 1 0 0 1 1-1h14a4 4 0 1 1 '
    '0 8h-1\\"/><path d=\\"M6 2v2\\"/>","Library":"<path d=\\"m16 6 4 14\\"/><path d=\\"M12 6v14\\"/><path d=\\"M'
    '8 8v12\\"/><path d=\\"M4 4v16\\"/>","Cross":"<path d=\\"M4 9a2 2 0 0 0-2 2v2a2 2 0 0 0 2 2h4a1 1 0 0 1 1'
    ' 1v4a2 2 0 0 0 2 2h2a2 2 0 0 0 2-2v-4a1 1 0 0 1 1-1h4a2 2 0 0 0 2-2v-2a2 2 0 0 0-2-2h-4a1 1 0 0 1-1-'
    '1V4a2 2 0 0 0-2-2h-2a2 2 0 0 0-2 2v4a1 1 0 0 1-1 1z\\"/>","Dumbbell":"<path d=\\"M17.596 12.768a2 2 0 '
    '1 0 2.829-2.829l-1.768-1.767a2 2 0 0 0 2.828-2.829l-2.828-2.828a2 2 0 0 0-2.829 2.828l-1.767-1.768a2'
    ' 2 0 1 0-2.829 2.829z\\"/><path d=\\"m2.5 21.5 1.4-1.4\\"/><path d=\\"m20.1 3.9 1.4-1.4\\"/><path d=\\"M5.'
    '343 21.485a2 2 0 1 0 2.829-2.828l1.767 1.768a2 2 0 1 0 2.829-2.829l-6.364-6.364a2 2 0 1 0-2.829 2.82'
    '9l1.768 1.767a2 2 0 0 0-2.828 2.829z\\"/><path d=\\"m9.6 14.4 4.8-4.8\\"/>","Drama":"<path d=\\"M10 11h.'
    '01\\"/><path d=\\"M14 6h.01\\"/><path d=\\"M18 6h.01\\"/><path d=\\"M6.5 13.1h.01\\"/><path d=\\"M22 5c0 9-4'
    ' 12-6 12s-6-3-6-12c0-2 2-3 6-3s6 1 6 3\\"/><path d=\\"M17.4 9.9c-.8.8-2 .8-2.8 0\\"/><path d=\\"M10.1 7.'
    '1C9 7.2 7.7 7.7 6 8.6c-3.5 2-4.7 3.9-3.7 5.6 4.5 7.8 9.5 8.4 11.2 7.4.9-.5 1.9-2.1 1.9-4.7\\"/><path '
    'd=\\"M9.1 16.5c.3-1.1 1.4-1.7 2.4-1.4\\"/>","School":"<path d=\\"M14 21v-3a2 2 0 0 0-4 0v3\\"/><path d=\\'
    '"M18 4.933V21\\"/><path d=\\"m4 6 7.106-3.79a2 2 0 0 1 1.788 0L20 6\\"/><path d=\\"m6 11-3.52 2.147a1 1 '
    '0 0 0-.48.854V19a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-5a1 1 0 0 0-.48-.853L18 11\\"/><path d=\\"M6 4.933V21'
    '\\"/><circle cx=\\"12\\" cy=\\"9\\" r=\\"2\\"/>","DoorOpen":"<path d=\\"M11 20H2\\"/><path d=\\"M11 4.562v16.1'
    '57a1 1 0 0 0 1.242.97L19 20V5.562a2 2 0 0 0-1.515-1.94l-4-1A2 2 0 0 0 11 4.561z\\"/><path d=\\"M11 4H8'
    'a2 2 0 0 0-2 2v14\\"/><path d=\\"M14 12h.01\\"/><path d=\\"M22 20h-3\\"/>","DoorClosed":"<path d=\\"M10 12'
    'h.01\\"/><path d=\\"M18 20V6a2 2 0 0 0-2-2H8a2 2 0 0 0-2 2v14\\"/><path d=\\"M2 20h20\\"/>","Trees":"<pat'
    'h d=\\"M10 10v.2A3 3 0 0 1 8.9 16H5a3 3 0 0 1-1-5.8V10a3 3 0 0 1 6 0Z\\"/><path d=\\"M7 16v6\\"/><path d'
    '=\\"M13 19v3\\"/><path d=\\"M12 19h8.3a1 1 0 0 0 .7-1.7L18 14h.3a1 1 0 0 0 .7-1.7L16 9h.2a1 1 0 0 0 .8-'
    '1.7L13 3l-1.4 1.5\\"/>","Music":"<path d=\\"M9 18V5l12-2v13\\"/><circle cx=\\"6\\" cy=\\"18\\" r=\\"3\\"/><ci'
    'rcle cx=\\"18\\" cy=\\"16\\" r=\\"3\\"/>","Headphones":"<path d=\\"M3 14h3a2 2 0 0 1 2 2v3a2 2 0 0 1-2 2H5a'
    '2 2 0 0 1-2-2v-7a9 9 0 0 1 18 0v7a2 2 0 0 1-2 2h-1a2 2 0 0 1-2-2v-3a2 2 0 0 1 2-2h3\\"/>","Trophy":"<'
    'path d=\\"M10 14.66v1.626a2 2 0 0 1-.976 1.696A5 5 0 0 0 7 21.978\\"/><path d=\\"M14 14.66v1.626a2 2 0 '
    '0 0 .976 1.696A5 5 0 0 1 17 21.978\\"/><path d=\\"M18 9h1.5a1 1 0 0 0 0-5H18\\"/><path d=\\"M4 22h16\\"/>'
    '<path d=\\"M6 9a6 6 0 0 0 12 0V3a1 1 0 0 0-1-1H7a1 1 0 0 0-1 1z\\"/><path d=\\"M6 9H4.5a1 1 0 0 1 0-5H6'
    '\\"/>","Columns3":"<rect width=\\"18\\" height=\\"18\\" x=\\"3\\" y=\\"3\\" rx=\\"2\\"/><path d=\\"M9 3v18\\"/><p'
    'ath d=\\"M15 3v18\\"/>","Footprints":"<path d=\\"M4 16v-2.38C4 11.5 2.97 10.5 3 8c.03-2.72 1.49-6 4.5-6'
    'C9.37 2 10 3.8 10 5.5c0 3.11-2 5.66-2 8.68V16a2 2 0 1 1-4 0Z\\"/><path d=\\"M20 20v-2.38c0-2.12 1.03-3'
    '.12 1-5.62-.03-2.72-1.49-6-4.5-6C14.63 6 14 7.8 14 9.5c0 3.11 2 5.66 2 8.68V20a2 2 0 1 0 4 0Z\\"/><pa'
    'th d=\\"M16 17h4\\"/><path d=\\"M4 13h4\\"/>","Milestone":"<path d=\\"M12 13v8\\"/><path d=\\"M12 3v3\\"/><p'
    'ath d=\\"M18.172 6a2 2 0 0 1 1.414.586l2.06 2.06a1.207 1.207 0 0 1 0 1.708l-2.06 2.06a2 2 0 0 1-1.414'
    '.586H4a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1z\\"/>","List":"<path d=\\"M3 5h.01\\"/><path d=\\"M3 12h.01\\"/><pat'
    'h d=\\"M3 19h.01\\"/><path d=\\"M8 5h13\\"/><path d=\\"M8 12h13\\"/><path d=\\"M8 19h13\\"/>","ListFilter":"'
    '<path d=\\"M2 5h20\\"/><path d=\\"M6 12h12\\"/><path d=\\"M9 19h6\\"/>","Menu":"<path d=\\"M4 5h16\\"/><path'
    ' d=\\"M4 12h16\\"/><path d=\\"M4 19h16\\"/>","CornerUpLeft":"<path d=\\"M20 20v-7a4 4 0 0 0-4-4H4\\"/><pat'
    'h d=\\"M9 14 4 9l5-5\\"/>","Clock":"<circle cx=\\"12\\" cy=\\"12\\" r=\\"10\\"/><path d=\\"M12 6v6l4 2\\"/>","'
    'TriangleAlert":"<path d=\\"m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3\\"'
    '/><path d=\\"M12 9v4\\"/><path d=\\"M12 17h.01\\"/>","Info":"<circle cx=\\"12\\" cy=\\"12\\" r=\\"10\\"/><path'
    ' d=\\"M12 16v-4\\"/><path d=\\"M12 8h.01\\"/>","CornerDownRight":"<path d=\\"m15 10 5 5-5 5\\"/><path d=\\"'
    'M4 4v7a4 4 0 0 0 4 4h12\\"/>","PersonStanding":"<circle cx=\\"12\\" cy=\\"5\\" r=\\"1\\"/><path d=\\"m9 20 3'
    '-6 3 6\\"/><path d=\\"m6 8 6 2 6-2\\"/><path d=\\"M12 10v4\\"/>","SquareParking":"<rect width=\\"18\\" heig'
    'ht=\\"18\\" x=\\"3\\" y=\\"3\\" rx=\\"2\\"/><path d=\\"M9 17V7h4a3 3 0 0 1 0 6H9\\"/>","Compass":"<circle cx=\\'
    '"12\\" cy=\\"12\\" r=\\"10\\"/><path d=\\"m16.24 7.76-1.804 5.411a2 2 0 0 1-1.265 1.265L7.76 16.24l1.804-5'
    '.411a2 2 0 0 1 1.265-1.265z\\"/>","CircleDot":"<circle cx=\\"12\\" cy=\\"12\\" r=\\"10\\"/><circle cx=\\"12\\'
    '" cy=\\"12\\" r=\\"1\\"/>","Circle":"<circle cx=\\"12\\" cy=\\"12\\" r=\\"10\\"/>","Navigation":"<polygon poin'
    'ts=\\"3 11 22 2 13 21 11 13 3 11\\"/>","CheckCheck":"<path d=\\"M18 6 7 17l-5-5\\"/><path d=\\"m22 10-7.5'
    ' 7.5L13 16\\"/>","Move":"<path d=\\"M12 2v20\\"/><path d=\\"m15 19-3 3-3-3\\"/><path d=\\"m19 9 3 3-3 3\\"/'
    '><path d=\\"M2 12h20\\"/><path d=\\"m5 9-3 3 3 3\\"/><path d=\\"m9 5 3-3 3 3\\"/>","MousePointerClick":"<p'
    'ath d=\\"M14 4.1 12 6\\"/><path d=\\"m5.1 8-2.9-.8\\"/><path d=\\"m6 12-1.9 2\\"/><path d=\\"M7.2 2.2 8 5.1'
    '\\"/><path d=\\"M9.037 9.69a.498.498 0 0 1 .653-.653l11 4.5a.5.5 0 0 1-.074.949l-4.349 1.041a1 1 0 0 0'
    '-.74.739l-1.04 4.35a.5.5 0 0 1-.95.074z\\"/>","Sun":"<circle cx=\\"12\\" cy=\\"12\\" r=\\"4\\"/><path d=\\"M'
    '12 2v2\\"/><path d=\\"M12 20v2\\"/><path d=\\"m4.93 4.93 1.41 1.41\\"/><path d=\\"m17.66 17.66 1.41 1.41\\"'
    '/><path d=\\"M2 12h2\\"/><path d=\\"M20 12h2\\"/><path d=\\"m6.34 17.66-1.41 1.41\\"/><path d=\\"m19.07 4.9'
    '3-1.41 1.41\\"/>","Moon":"<path d=\\"M20.985 12.486a9 9 0 1 1-9.473-9.472c.405-.022.617.46.402.803a6 6'
    ' 0 0 0 8.268 8.268c.344-.215.825-.004.803.401\\"/>","BookOpenText":"<path d=\\"M12 7v14\\"/><path d=\\"M'
    '16 12h2\\"/><path d=\\"M16 8h2\\"/><path d=\\"M3 18a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1h5a4 4 0 0 1 4 4 4 4 0 '
    '0 1 4-4h5a1 1 0 0 1 1 1v13a1 1 0 0 1-1 1h-6a3 3 0 0 0-3 3 3 3 0 0 0-3-3z\\"/><path d=\\"M6 12h2\\"/><pa'
    'th d=\\"M6 8h2\\"/>","LayoutGrid":"<rect width=\\"7\\" height=\\"7\\" x=\\"3\\" y=\\"3\\" rx=\\"1\\"/><rect widt'
    'h=\\"7\\" height=\\"7\\" x=\\"14\\" y=\\"3\\" rx=\\"1\\"/><rect width=\\"7\\" height=\\"7\\" x=\\"14\\" y=\\"14\\" rx='
    '\\"1\\"/><rect width=\\"7\\" height=\\"7\\" x=\\"3\\" y=\\"14\\" rx=\\"1\\"/>","Copy":"<rect width=\\"14\\" height'
    '=\\"14\\" x=\\"8\\" y=\\"8\\" rx=\\"2\\" ry=\\"2\\"/><path d=\\"M4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10c1.1 0 '
    '2 .9 2 2\\"/>","Home":"<path d=\\"M15 21v-8a1 1 0 0 0-1-1h-4a1 1 0 0 0-1 1v8\\"/><path d=\\"M3 10a2 2 0 '
    '0 1 .709-1.528l7-6a2 2 0 0 1 2.582 0l7 6A2 2 0 0 1 21 10v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z\\"/>","Pane'
    'lsTopLeft":"<rect width=\\"18\\" height=\\"18\\" x=\\"3\\" y=\\"3\\" rx=\\"2\\"/><path d=\\"M3 9h18\\"/><path d='
    '\\"M9 21V9\\"/>","Hotel":"<path d=\\"M10 22v-6.57\\"/><path d=\\"M12 11h.01\\"/><path d=\\"M12 7h.01\\"/><pa'
    'th d=\\"M14 15.43V22\\"/><path d=\\"M15 16a5 5 0 0 0-6 0\\"/><path d=\\"M16 11h.01\\"/><path d=\\"M16 7h.01'
    '\\"/><path d=\\"M8 11h.01\\"/><path d=\\"M8 7h.01\\"/><rect x=\\"4\\" y=\\"2\\" width=\\"16\\" height=\\"20\\" rx'
    '=\\"2\\"/>","ScanLine":"<path d=\\"M3 7V5a2 2 0 0 1 2-2h2\\"/><path d=\\"M17 3h2a2 2 0 0 1 2 2v2\\"/><path'
    ' d=\\"M21 17v2a2 2 0 0 1-2 2h-2\\"/><path d=\\"M7 21H5a2 2 0 0 1-2-2v-2\\"/><path d=\\"M7 12h10\\"/>","Exp'
    'and":"<path d=\\"m15 15 6 6\\"/><path d=\\"m15 9 6-6\\"/><path d=\\"M21 16v5h-5\\"/><path d=\\"M21 8V3h-5\\"'
    '/><path d=\\"M3 16v5h5\\"/><path d=\\"m3 21 6-6\\"/><path d=\\"M3 8V3h5\\"/><path d=\\"M9 9 3 3\\"/>","Shrin'
    'k":"<path d=\\"m15 15 6 6m-6-6v4.8m0-4.8h4.8\\"/><path d=\\"M9 19.8V15m0 0H4.2M9 15l-6 6\\"/><path d=\\"M'
    '15 4.2V9m0 0h4.8M15 9l6-6\\"/><path d=\\"M9 4.2V9m0 0H4.2M9 9 3 3\\"/>","GripHorizontal":"<circle cx=\\"'
    '12\\" cy=\\"9\\" r=\\"1\\"/><circle cx=\\"19\\" cy=\\"9\\" r=\\"1\\"/><circle cx=\\"5\\" cy=\\"9\\" r=\\"1\\"/><circl'
    'e cx=\\"12\\" cy=\\"15\\" r=\\"1\\"/><circle cx=\\"19\\" cy=\\"15\\" r=\\"1\\"/><circle cx=\\"5\\" cy=\\"15\\" r=\\"1'
    '\\"/>","GalleryVerticalEnd":"<path d=\\"M7 2h10\\"/><path d=\\"M5 6h14\\"/><rect width=\\"18\\" height=\\"12'
    '\\" x=\\"3\\" y=\\"10\\" rx=\\"2\\"/>","RefreshCw":"<path d=\\"M3 12a9 9 0 0 1 9-9 9.75 9.75 0 0 1 6.74 2.74'
    'L21 8\\"/><path d=\\"M21 3v5h-5\\"/><path d=\\"M21 12a9 9 0 0 1-9 9 9.75 9.75 0 0 1-6.74-2.74L3 16\\"/><p'
    'ath d=\\"M8 16H3v5\\"/>","PanelLeft":"<rect width=\\"18\\" height=\\"18\\" x=\\"3\\" y=\\"3\\" rx=\\"2\\"/><path'
    ' d=\\"M9 3v18\\"/>","AlignLeft":"<path d=\\"M21 5H3\\"/><path d=\\"M15 12H3\\"/><path d=\\"M17 19H3\\"/>","C'
    'hevronUp":"<path d=\\"m18 15-6-6-6 6\\"/>","Flag":"<path d=\\"M4 22V4a1 1 0 0 1 .4-.8A6 6 0 0 1 8 2c3 0'
    ' 5 2 7.333 2q2 0 3.067-.8A1 1 0 0 1 20 4v10a1 1 0 0 1-.4.8A6 6 0 0 1 16 16c-3 0-5-2-8-2a6 6 0 0 0-4 '
    '1.528\\"/>","Store":"<path d=\\"M15 21v-5a1 1 0 0 0-1-1h-4a1 1 0 0 0-1 1v5\\"/><path d=\\"M17.774 10.31a'
    '1.12 1.12 0 0 0-1.549 0 2.5 2.5 0 0 1-3.451 0 1.12 1.12 0 0 0-1.548 0 2.5 2.5 0 0 1-3.452 0 1.12 1.1'
    '2 0 0 0-1.549 0 2.5 2.5 0 0 1-3.77-3.248l2.889-4.184A2 2 0 0 1 7 2h10a2 2 0 0 1 1.653.873l2.895 4.19'
    '2a2.5 2.5 0 0 1-3.774 3.244\\"/><path d=\\"M4 10.95V19a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-8.05\\"/>","Pin"'
    ':"<path d=\\"M12 17v5\\"/><path d=\\"M9 10.76a2 2 0 0 1-1.11 1.79l-1.78.9A2 2 0 0 0 5 15.24V16a1 1 0 0 '
    '0 1 1h12a1 1 0 0 0 1-1v-.76a2 2 0 0 0-1.11-1.79l-1.78-.9A2 2 0 0 1 15 10.76V7a1 1 0 0 1 1-1 2 2 0 0 '
    '0 0-4H8a2 2 0 0 0 0 4 1 1 0 0 1 1 1z\\"/>","MapPinCheck":"<path d=\\"M19.43 12.935c.357-.967.57-1.955.'
    '57-2.935a8 8 0 0 0-16 0c0 4.993 5.539 10.193 7.399 11.799a1 1 0 0 0 1.202 0 32.197 32.197 0 0 0 .813'
    '-.728\\"/><circle cx=\\"12\\" cy=\\"10\\" r=\\"3\\"/><path d=\\"m16 18 2 2 4-4\\"/>","Lightbulb":"<path d=\\"M'
    '15 14c.2-1 .7-1.7 1.5-2.5 1-.9 1.5-2.2 1.5-3.5A6 6 0 0 0 6 8c0 1 .2 2.2 1.5 3.5.7.7 1.3 1.5 1.5 2.5\\'
    '"/><path d=\\"M9 18h6\\"/><path d=\\"M10 22h4\\"/>","Torus":"<ellipse cx=\\"12\\" cy=\\"11\\" rx=\\"3\\" ry=\\"'
    '2\\"/><ellipse cx=\\"12\\" cy=\\"12.5\\" rx=\\"10\\" ry=\\"8.5\\"/>","University":"<path d=\\"M14 21v-3a2 2 0 '
    '0 0-4 0v3\\"/><path d=\\"M18 12h.01\\"/><path d=\\"M18 16h.01\\"/><path d=\\"M22 7a1 1 0 0 0-1-1h-2a2 2 0 '
    '0 1-1.143-.359L13.143 2.36a2 2 0 0 0-2.286-.001L6.143 5.64A2 2 0 0 1 5 6H3a1 1 0 0 0-1 1v12a2 2 0 0 '
    '0 2 2h16a2 2 0 0 0 2-2z\\"/><path d=\\"M6 12h.01\\"/><path d=\\"M6 16h.01\\"/><circle cx=\\"12\\" cy=\\"10\\"'
    ' r=\\"2\\"/>","Archive":"<rect width=\\"20\\" height=\\"5\\" x=\\"2\\" y=\\"3\\" rx=\\"1\\"/><path d=\\"M4 8v11a2'
    ' 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8\\"/><path d=\\"M10 12h4\\"/>","LogIn":"<path d=\\"m10 17 5-5-5-5\\"/><pat'
    'h d=\\"M15 12H3\\"/><path d=\\"M15 3h4a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2h-4\\"/>","Signpost":"<path d=\\"M12'
    ' 13v8\\"/><path d=\\"M12 3v3\\"/><path d=\\"M2.354 10.354a1.207 1.207 0 0 1 0-1.708l2.06-2.06A2 2 0 0 1 '
    '5.828 6h12.344a2 2 0 0 1 1.414.586l2.06 2.06a1.207 1.207 0 0 1 0 1.708l-2.06 2.06a2 2 0 0 1-1.414.58'
    '6H5.828a2 2 0 0 1-1.414-.586z\\"/>","Building":"<path d=\\"M12 10h.01\\"/><path d=\\"M12 14h.01\\"/><path'
    ' d=\\"M12 6h.01\\"/><path d=\\"M16 10h.01\\"/><path d=\\"M16 14h.01\\"/><path d=\\"M16 6h.01\\"/><path d=\\"M'
    '8 10h.01\\"/><path d=\\"M8 14h.01\\"/><path d=\\"M8 6h.01\\"/><path d=\\"M9 22v-3a1 1 0 0 1 1-1h4a1 1 0 0 '
    '1 1 1v3\\"/><rect x=\\"4\\" y=\\"2\\" width=\\"16\\" height=\\"20\\" rx=\\"2\\"/>","Pencil":"<path d=\\"M21.174 '
    '6.812a1 1 0 0 0-3.986-3.987L3.842 16.174a2 2 0 0 0-.5.83l-1.321 4.352a.5.5 0 0 0 .623.622l4.353-1.32'
    'a2 2 0 0 0 .83-.497z\\"/><path d=\\"m15 5 4 4\\"/>","Waypoints":"<path d=\\"m10.586 5.414-5.172 5.172\\"/'
    '><path d=\\"m18.586 13.414-5.172 5.172\\"/><path d=\\"M6 12h12\\"/><circle cx=\\"12\\" cy=\\"20\\" r=\\"2\\"/>'
    '<circle cx=\\"12\\" cy=\\"4\\" r=\\"2\\"/><circle cx=\\"20\\" cy=\\"12\\" r=\\"2\\"/><circle cx=\\"4\\" cy=\\"12\\" '
    'r=\\"2\\"/>","Landmark":"<path d=\\"M10 18v-7\\"/><path d=\\"M11.12 2.198a2 2 0 0 1 1.76.006l7.866 3.847c'
    '.476.233.31.949-.22.949H3.474c-.53 0-.695-.716-.22-.949z\\"/><path d=\\"M14 18v-7\\"/><path d=\\"M18 18v'
    '-7\\"/><path d=\\"M3 22h18\\"/><path d=\\"M6 18v-7\\"/>","Stairs":"<path d=\\"M3 19h5v-5h5V9h5V4h3\\"/>","L'
    'ift":"<rect x=\\"4\\" y=\\"2.5\\" width=\\"16\\" height=\\"19\\" rx=\\"2\\"/><path d=\\"M12 10v11M8 7l2-2 2 2m1'
    '-2 2 2 2-2\\"/>"};\n'
)

FONT_REGULAR = (
    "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"
    "5iy6SjZ5LqvkLGn0r8FlCTywwzhtorvOuLvgg3pGWIMPfPigyji7m9wLZ3Hmi+4Jytw8tXYntTMq3Xn3c951eLeV6Cw+yfCJrqh7"
    "5FT0ttHbRm8bvW30ttHbRm8bvW30ttHbRm8bvW30ttHbRm8bvW30ttHbRm8bvW30ttHbRm8bvW30ttHbRm8bvW30ttHbpvLFqHwx"
    "Kl+MyhdDbxu9bfS20dtGbxu9bfS20dtGbxu9bfS20XsXeu9C713ovQu9d6GTjU5aH5uaY1Fz9GxplmI6vYH0dsXMVKFTXMrjMnAf"
    "uB88AJaDB8EK8BBYCR4Gj4BHwWNgFVgNHgdrwBPao+AtUAV8oBpsBn6wBdSAWhAALSAHiuR5Ht+ldivzWIw+bZ4mMd6Luy1mDU5T"
    "BVtZUWNoV20qn64LBf30mvlP9n8dDaOsivWcdZ2U8U4Ter8NG+/qjkq6q77kXSYj8FNCnSj9zVr96b4eZxS95jYwiu2NotfqZs5X"
    "zwh5VmaO+s69TsAfOfyRwx85/JHDHzn8kcMfOfyRwx85/JHDHzn8kcMfOfyRwx85/JHDHzn8kcMfOfyQww85/JDDDzn8kMMPOfyQ"
    "ww85/JDDDzn8kCO6MDk1klMjOTWSUyN+oJNnRRzAzCpjhk2iil5BpLM0W3ADJzJBzsP/afyfxv9p/J/G/2n8n8b/afyfxv9p/J/G"
    "/2nyS5NfmvzS5JcmvzT5pckvTX5p8kuTX5r80uSXJr80+aXJL01+afJLk1+a/NLyB1z5JPw/BZ4Gz4BK3n8LVAEfqAabgR9sAW/j"
    "jRqea0EAvOummAcp5kGKeZBiHqSEFVw+BA2gEbSwX46KUooT9NworJ96jsRwRT3zJEZ1aaBD2ElnsJPOYCfzJkx12cXK1s/0FY6p"
    "TePw3kSqC/2l/Aje8vCWh7c8vOXhLQ9veXjLw1se3vLwloe3/A/aXR9KN+11ztIb5qLkYrGqdyGXuGFgHPV0Ip3BZBiYw/Ncqub1"
    "rByKPVNU1DgVJcG81A46hf0Lc7RORtIrxeiVYvRKMXqlGL1SjF4pRq8Uo1eikwW9QG98OIsaNBtcCa4C85ij3/RLUfqlGP1SjH4p"
    "Rr+kV4g2RswaxgsaWUYjHSXz2/Q2upeawcrfxsrfxsrfxsrfxsrfxsrfxsrfxsrfxsrfxsrfxsrfxsrfxsrfxsrfxsrfxsrfxsrf"
    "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"
)

FONT_BOLD = (
    "d09GRgABAAAAAF0gABAAAAAAq6QABAEGAAAAAAAAAAAAAAAAAAAAAAAAAABHREVGAAA8YAAAAI0AAAC6EtsQCUdQT1MAADzwAAAb"
    "KQAANswtZQZHR1NVQgAAWBwAAAStAAAKFIBVhBJPUy8yAAA3wAAAAE8AAABgYiv161NUQVQAAFzMAAAAUQAAAFpXFUBbY21hcAAA"
    "OBAAAAKNAAADXEhvl/RnYXNwAAA8WAAAAAgAAAAIAAAAEGdseWYAAAFsAAAvuQAAVnK4LtZYaGVhZAAANLAAAAA2AAAANiTil1po"
    "aGVhAAA3nAAAACEAAAAkCIIEBWhtdHgAADToAAACsQAABtCZ8ESRbG9jYQAAMUgAAANnAAADalkEQyhtYXhwAAAxKAAAAB0AAAAg"
    "AcQAxm5hbWUAADqoAAABnAAAA4hqFZG7cG9zdAAAPEQAAAATAAAAIP+fADJwcmVwAAA6oAAAAAcAAAAHaAaMhXiczXwJfBTHsff0"
    "rKRFN9LualfHnrOHVtLet7SHrpWEJHQihECAOCVAAmGBBOYyxqDY8QGY0wbf+LZjnuMktkkcJ895dkJebCchdozv5AXffr4ettHs"
    "V90zml0hsJP3+37f78PeWek/3VXV1dXVVTU9omgqj6LoR+lTlJhKp6gR5JIwIofI5NPK8xB1NHbTz3+h1KPlDH1qopbWTbxx+6pV"
    "sRjXR/SLFCOFKIoSo7upjyhKwI8I+H3Ucwn4UQE/Qf0hAd8h4HdQ/5GAx+nfNYX+oIA/SN3L4TEL/WP6lIA/jP6U0P5FAb+f+jQB"
    "HxbwB6jH4ZvoQrQFdJFNSbAutDKtzCVj4KrNcSDQiSwPbUIfsV98/DHKYIfYZ0V+1EifWvPkwHNr6K6Jh8YHBoAAFQVSc4CKhCqi"
    "DEAnR+vMy5NJU1LEPhWNvxmTy+n1uI0M45n8IYrUs5a7rE2WmfamUu/Kxruu9wXDvuuu9vh83p30KWu7x9NgEqXTtharf65jrdNm"
    "86ywl5U6KBiBNfYFjP55SklRUZ3R6HF7vS5nnpwxGhldSopMmpcHXHyulBS0Y9Xh9vbDq3bcJb05s7Mm3GO394RrOjIPSO/KWHD3"
    "mjX39G4f8Ucq1jQ1DpZXeIa2gqYIbTITmfxMf0s0yOFHBfxe6nUOZ7/Csgj4Q0gRmxDabxHwO5GDaBzr6iDoKo2SYU25eE0RDWHN"
    "YNW8f+Xts2fftmVZ79xlJSXL5vbSp7qPr159vHuDf9WsxlV+oE6oEGlyeWluJNKkAH4n2EUKpg4zw/8OP2VR+RTV6dHK0CV5pqBt"
    "7O8/wHxvv3L5Qo7vQmQYGWFfu4g76B9zzwGq6WSuZZP/RdFp9mlkYl9FUfrU0E9X/WqIlzSH6DOP1+dPiKQcfkTA7+NHwOFHBfxe"
    "6sgl8RNT8B0Cfge1NwHfIuB3Uh8k4HF57poizyCPp6AH1xIU1pmcrLM8fp35KIrXQCZoIDVBAzlR9Dz7DEJsDEb/9Gr2DG+pL4Gl"
    "6r/TUhmPNocxObJotGn5gY45t63dcrficHZ7ZW2f07kw0rs49WHk3paWV9GS0XPnmsETi0ZXWT3Bwabm1b5lrSvYbT1ai5y3uJeI"
    "RrW8Rv/BW+g5LIOAH0dRwaJfIhrS8hYapSZX825iM8RDLslx5WjhI8K2w45P/HJcgnqJd4QPsg0NUVQSrHuKPif0yeYsTZTQs4g+"
    "fXp84pnxXLQAfTQ4yEqmUiAapU4TCnhV5ETH8U0yA1/Qz9GnkoyUCUtJOXnPCP6KYsk8msh83S0BNAZzjExEBxx63wcY/RLQImI7"
    "HHriS4wCHaQnlsOhd3zE2wF1mmiFQ+9suBS3uwi33wGFKLEZDn3wdxj975iFeonYDIc+/N8YfRXaVhIPzKEPYIBSxr5Ar8Coc3n7"
    "cHEW4fWACqQpiKrt949LTGqVIWd8Y4Z7RYPGli8vVaFP2JxVw5N2ODa5El05EhdCjEgsi45P3MvGUOqJ56roU+wHSMZ+wPagcN15"
    "MkKwhzEin4u3h5RJm0ZgulQyRwvW8zhywSw8sgr3ysd3iQY8nL7zeW1Bn9/zqBgdRMHYeY4HpiXgx6kLVLx9HPdRMUoBXlEO45CT"
    "2U/FtmPgbEcmR44PQAiUNrx8mN3PycJJKnKQXQtLKnFIXDlMjkME+3hO9M4zf7pz/Mk1T8G4m9ATYF9n2OvRBrZkUlsHBW0hB/Bg"
    "4ArjrB4fZ38BXZToXejyDqsSfCwecZD3XP8jeArO9wZ5D/UqNanXg2RsQV6vloT2wwL+APVzTt8xPZFGFpcGO2Vui/RMylXa4gmZ"
    "NYWCdJJwk24kX+XEQuL9BK/id8DDZFPqKT6GeHjTpH/nnQ36wcpj8+YdW9l/rLv7WH/lQrd7YWVkkdu9KKMXdsO7e7nr5orBxqY1"
    "5eV4W6yY9BTvEE1Uc5pAEiqOHxHw+3gfy+FHBfwE9WUCvkPA7+DX8sX075pC/24Bv4e3Ig4fFPAHqd8Rz1UA+KegCxGsV4bEdkj+"
    "PRopoLt3TDz4Ea+W493dx/srF7lci0AtcMU+6PKqESQZFiR5ANsCNytJUhKhWPCsWGmPO0xjz++Jb5daTxY9bYKunrV1odPZu3VW"
    "1ZgRPcG+jGaynyIr25Rf36kNLvb7FweDfX5/X4anb3db2+4+j8veTXbaLnVZ3tR542ONOrCwDM7GJqMyhsnJiYdhKV3DXvdw946x"
    "qkCgCvxC+dJI+dIQex5trHC4AwlUsvAqBUuVCfEDI4uHc+NXzQE667qv2lQZCFRuok/t8S+NBJYG93xebnf58exYY/uJpfKzExW5"
    "kOF7Zoe2xG5FyexTl7HatWgfu27p5U2X28saiQZmYg82RQcukUuC4npI7lqL5d/2t737j7BXj4bKA+FR0MaSCv+SCvZj5GZPow1B"
    "hyPAr+hGYq9tvGc4Jaz0RmL3bbxnuE3wDI3EM7Tx3vAz4gEsYD1W0IiTW7kml4rmIjIrbYorRs5YacaIFaKi5Vw8jbzNY1F0E1J5"
    "DBpbgdJVY+jsDg1G69dE0F6UX6YqKM3PLwsy7nnu8qEM9/J6tVMpMxaoiovkmYXzGyPz7Y7esNycj3KZgnxdviw919FS6VtUjmUl"
    "MpGxzZkSr3H4UQGfjMssEP9aSXTB4Q9Rr5H41wJjTsSPU5+TMReCjspJ9gWzAYGPjMk593tafZpuHRqaOIkpkhaEUw/p+Rh1PXUa"
    "48CpnGiRw/+NeolwKgROifhx6n3CKQISr+X8K/GL2L8m7q4paM7s7Y3juiqLtUo33rwzI7y1Dz3Ktrvrdbp6N/oR29G3NQz0CR2i"
    "kYW8Rt4mI+fwIwJ+H/VkAn5UwE9Qv07Adwj4HdTTCXic/l1T6N8t4PdQv03ABwX8Qeooj1vxeAX8cWiPhPYvCvj91LsJdIYF/AHq"
    "PqI32FXpx7kZWiIiu6sIZcX2/urXN8HOPfGftHOiFloVwJJ+m9+DuVakJc6lX/7Z3iv3Hrx+y76f37nnh9DldZohn1rEsjTmTPoS"
    "Da3iNIRWE854Q9sBNCFjGpGIXHKHzyWSQGAs1r7+1rFbbjjy2tvHbr0RLUM9n3zC3sne/fnn0CcL+gzxkbgHBGFACNk3Hx49UXjP"
    "kQ+/Qr9h70Xz2fKvgCtpSfQ8yM/j80QPHH5UwE9QDybgOwT8DuouIqWDz34IR6TFYbFW5kA1EPufZU+hugH0t+EBtmgY03AI2cYw"
    "z/MhKo4fFfB7qRsS8C0Cfie2BeI7x+h3E3ynySf/Xt9Z9fzV59gTl3Gd1/676p1tl/ecNOUG68iikyA3sFNU9yQvF8dAzJDdLE9G"
    "0haRzxmmfZ5Jxh9GOky2xQ3bpCWM0ZOyKzm0Ilw/4L8iO11V7KQLzKocUb/alJuryzBHS6x1xQaHQqvztpbZ51ezz8+WahSZAxJt"
    "aT7KLsqVFmSBTjhJvgadbCQ6uZl6mOiKw98U8CPUrgT8jIAf4jNLDn9SwPdSexLwOP39U+if5PEUdOtyDrXQEjpJaH07csVbi5QC"
    "fpR6NIHK0wKVW4bwfAIquga066FqqKbL6lcuzK5YS7YGnyuLZnRGExc4xFVucHHz/lVld6llcf0uaYmWwaoPLgtVLFBq5rsb10UQ"
    "ze4XaTxqszNzPLN6SahqtU5a0VSgcWmT16hgPrRI+3dR2KJ0wsTUlVgbivU2hVbjaSnTazWG6uFZaYpMo0dpVDrabR6rqix/QOPR"
    "puBJKpz5otOvsILNVMNYF9IvUtLJfBeWLuyzOd8RkA6aQraZ2ZvGFa0VdUORyODK4pBOFyo2hRgmlCFl8qroF9l3GFt0bHbTptpR"
    "Q1VpaY3BUA1XPaxEJ/CzgBbVl8muue2UFIK8zaPV1aPNS67JvSk1YGJ86lyNpaCgVJVyU+7ujNrR5pax6MoeppipsTI+kzRXq+ju"
    "x7PHccC2sZO3vaeoOP6ugB+mjnE47FEWYh0cfhv1F7JHce2fEvB9uC4HGsP47ESNTY4Bpya4IjBNYbroUDiyLurtyB/flJ1tCadx"
    "CjOGscJqNzXNHosWG1D+hD0qM+aNYlVVg8JKyqoNk3J/RL8N2fQeLl+jN0FsJCL4QZBDBNlYMUVVYaf2z0gTRD3sDd8hEe1pb594"
    "5rvF4ri30M9BhGbm4uU4Z6sIoiLRpUxHBFkiCrVsrq3Z0GysKcrUl7mUO1yNtryGLU36oH7yfyUyZNRubGzaUC3N01SFfPll/UNr"
    "nL3jDSNMpaWskmEqyyyVDHqsbVFbgkUZLs6lpGJw9DxzocCYRSN388aqqg2zm4bDNNuPJKKITVeuVfsNBkfGdVnVfRlVG2e3bo5W"
    "D9en5Wd2OPzqSofSHNJq8m3NZVPt6zrevk4l2NebAn6EOnCR3V3H291tCfgZAT80BX9SwPdShxLwpwR8H/Xf1KXk2T9FnpM8Dr5w"
    "A4f6eWvnWt9OPQO5NQ3WTCFs1TjqhiiPODYZqE5GSkE9Ja2ecImm8DQK0IZII2Sz6onX0Pj69VQSVRZT0MWgfwsVomZRs+Oz4JML"
    "5TJsBSawC49PLvapRHxILJq+HeLAXod7+UwuGSpsGKzQR90uq1nt0WpshcaAqzVozlyzZLsxXaZxF1d3FTtWtkQWOBwLIpUL7PYF"
    "lSa73WR0OK7M+8M5pt7NhF251dmWArkme6ZaVqhLSsqWFWTKR9Rbq1PSU2eIUowRq6XVgbY5Ol2uTqcTXx39xSaT2WwyFR/ra8Ma"
    "48aH5/UgP6/bKQEXZQn4MT4G5No/JeD7qNdIDALZJmj+RVyVxLUaBz/uHCbHzdloTvV4fqcvMrdsj9Or9arBi75ebPMsb2TfRLJg"
    "lSZUwn6J/Y8CLk1k3RcI1eFLUVPAOv9kXDEngSJe2b+7HF0vSPk6/Wegy9VocmB6YHaALMxNdLxGb7PpDTYbOs/OoEOlWm0p/nDj"
    "ol5A5yergNXjuAXoAeyI+pbY5TFifzfPxDW1c7iCR7TJoUfOYRRyK5RP1gKHHvoMo5ATIC1ZCRy6932sX8KP6JdD99VRl+C2n3B7"
    "ASjUkDXAobe+gNGPYxbqPwUKRkwB7t3+Mb73MvQIkL2f63HLy5i6N6ZHL9J/Bh98K6lo3keyQTr2bkxPvQE6y8CzUk8ya74kJElQ"
    "ntKsKcRFoTUGq9UAn7MjBUq6ZOIv4SadKF/QJE0sxA0zm0Kl4TgeImmIVYEeuv4vz97+NVKwWeNI+jf23TXsU/SLE3asC8ijoAdI"
    "ez+fR709aWugoxfjc8K3J1oSvQztH+R910zqFU6naDXZYzj8IPUFlcHRx3T49inoeJSfAfQQ/aLQ2kf9leyM6bhmS7iK4xXBdJRz"
    "ehyp1y9cz16DpeCkEw2Dxygm0sl525VfwoYT1sZYuqLVZQzasovme6rnWfbYHBpn4bjdqXYUovM1+lKpUWm2epbPYt9AecFKTbCE"
    "/UL4gV99ZcAzbwrPqRzS5F0VkbmWPS6PzqNC5ztK3G6g9zohU1HCfs6PHehgOzvJa/AMFcffFfDD1M84HGaojPjbk/wMfZXQ/mkB"
    "vwXn5ljOmJ7Iqb5IzniZcarAwVC3paTFEyrWFk4V+2FcdCxQooZJ4bnIxQ60/7m6o71hpKZmQ8MsfJ2l86ixC/bCNaNmbHbrWE3N"
    "WEvLWM1GTbXDUaXVVjkc1ZrJXcdO9PPTabujnaz7n07bHe1k5f902i5oJ2v/p9N2wUT6+y9D/wB1gpoh4Cd5nOyCYJ9FgHpBE/9C"
    "1bEI/dsA23p3w4bqSaU0aHmlaDQe7PMurxhBjqcF+W7BuwgXR4nuBklMlI+KTI2jLpdJTJdtMpdADk6wikVq7dJw4/owQuz1Iq1H"
    "Z3ZnQAKxNBxaptUsLNfGJxNp34f4R+XSZXBiW0rMVi7yMfi4xMFSXGyZMph/d/jlXOagh8whiYuDu7Gt8gkmNlUQM0dykZTVm7Jn"
    "loXM9YORysGov71gV0LecJb+U12eQV431tw8VmvWs++iOn11QuIg8HuRmzHgl/N97MYvz030MPsOsItuugw7vFb0EOXzo4vmEB7x"
    "8p7DB1754gXzG0Vred3aSOXaKLgpSJDYLxOi6rNIp7dGNzU1j0UljKJ6ogzVTYmoiYdCVwPHmfzKh+FBAJZFy2TVmzJzffWlVpXL"
    "KEXnF2qtBTdlqb3m9yZ98dVkPTzH7bLbJ9Fx4o049HAf74swBwE9XoM9jin2Bfob8LVdXNE04pBtaoKGxzlZz5wZXVmetCdZUVxU"
    "qMtRWLX6qFdj761asDptR4pZpzfmW7Xl85zuxRllLQ6JOje7IEsmzxKLZRqnwVJf0tEgLyyQZeVlizPUAa+9qQTk4yTBY3mB9x2c"
    "j+Dwd3kcRjNKUPYrLLfQ+jbqJMnbTDDKRPw4rsHBOGtiX9H302dhneFxmlwkMMVxKZ7XsIiPPPGGMLnwskRkvJyNodd6N6RtT7KZ"
    "9CaDp70h32DIL3eFKnaHNrY3rfYr4NeZJSVNVc7etCU9JptWqTTkKiushYaifI3MaK4uZ3PQNzUrA7Y2h7pUJVdkZUhl2YXNFc4W"
    "HEOBP0Y76Z04Cl+C7cwDrt7nIuc6pHkQiCODp7Vs7tzsTbt3q/TV2tk1Z9Zfe+36V3QFI1gTuPej9Dcw4j/wT/T8lAHjoKHT9E4B"
    "v436FdGQGjS0MwE/zkeoQfBRRojk8vjqBqm+ThZfIZlMSWFD3dZx2Gfc6j2j6XlzM1zLZiED+14orK4oRZnsjI5SF9AndMg8/nFK"
    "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"
    "zMRgJgYzMZiJwUwMZmIwoztBDGZiMBODmRjMxGAmBjMxmInBTAxmYjATM9dVqkA12A52gP28fghX9nRX0wF2wlDEfKvRzy2nC5Sp"
    "C6n4UfhhtLsUX/wR7SuZ44OyRnLkPCrZopItKtmiki0q2ZJTeL236KsI50k/0B8MAPlgIBgETgODwengDDCEzw0Fw8BZPB8BzgHn"
    "gu/JGPm+XCw/4HEBOE8mygXc6tXihdxfBC4Go8APwSXgUjAajAGXgx+BKwBzHp3ForNYdBaLzmLRWSw6i0VnsVhdWnQXi+5iyc/Y"
    "/1owmcfXcX89mAIK8dNUcAu4FUwnk9YV6CyynA3mgLlgHp+9l24yH9wH7gcPgAfBAvAQeBg8AhaCx1gxPA6eAE+CRWAxeAosAUvB"
    "0+AZ8Cx4DiwDz4Pl4AWwAqwEq1hNvAheAi+D1czxG8A74F2wERSD90AJ+38ASoEPfAg2gc2gDJSDLcAPtrL/n0EFqATbyLEKVIPt"
    "YAfYz36H6Gc51FwPaqwnbsIbuGuf941F1Luuv5861N/LLPW+t1uK28p0B8RxS+hGa1mFVrIKrWQVWokD76QrracrracbraUbrcWR"
    "fzTX/n8j56nbgf4W7Rc408GZDs50cKaDMx1c5uAyB5c5OMHBCQ5OcHCCgxMcnODgBAcnOLjAwQUO6jt0uj10uj10uj10uj10Yj+d"
    "OEAnDtD1fHQ9H13PR9fzobiDinFUjKNiHBXjqBhHxTgqxlExjopxVIyjYhwV46gYR8U4KsZRMY6KcVSMo2IcZeIoE0eZOMrEUSaO"
    "MnGUiaNMHGXiKBNHmTisx2E9Duv7TB1n1ppRM9MMYJWX71Yo6sesr8a4j8GsBbMWzLL+lAK64Fl0wbNYZ21mneVjnbWZdZaPdVYR"
    "66widTOPC8FUPc9wdH2NKMSR9Ko4122G72b4bobvZvhuhu9m+G6G72b4bobvZvhuhu9m+G6G72b4bobvZvhuhu9m+G6Gbz98++Hb"
    "D99+0VfWbgP/Bn6p13ng1+DfwW/A7eA/wG/NVYPX0caHNr52tGmmbw2HHz8zcSWurMSV1XD1Ptkk4Koarnw4MwRfQfhaBVf6Gukf"
    "yfIOpWO4hZkhwcyQYGZIMDMkmBkSzAwJZoYEM0OCmSHBzJCAkQoYqYCRChipgJEKGKmAkQoYqYCRChipgJEKGKmAkQoYqYCRChip"
    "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"
    "DrgIDKW8CaywlgXy5ft03ZdBHMZF3b3H2M39un3fmYiZbup1+3abt8wRc9pc4KCq4Kh+CZzhQmmMS98JUUeV9T3Y69EJ1fghDGj1"
    "ALf4dhzS+yhOYK/ouKw+lmHHzqw7zmg9045tvh3H3Nq1z9iedUe2M3apc6V2jOBd4YD9wqFxslvV+VKy2WMTV9ZTctm07fBJpcc8"
    "XWqTevG1M7POJ5EpExuzSlyJSq9PIlOk+7NKXNEx4JMYi6Tfl826AdlivV7TKVNs+3THxsdyg497JSo9qn6ffndX7lQXnKivhOyN"
    "i98v+YQsjo+zr1kZSckltD8+Pm/u5sZwJO3mliKSnCdL1XU1U+xKst+r69qe7+tDMa9H9Cbn9hh/hePv0Vzx86sdf0QTxc+vcvyz"
    "OHcVf5rrCo1pVhYhR9NjsqaE5p+d/baPqctpMqVJTVFvaWZLxpmofxNugkDTazPM/9nGzboAAAB4nB2KywmAMBBE32xA4kVEclKw"
    "ApvypIKgYECwNotz4xzmwzyEiAQg/T5hx3k9inAva1aNtjzv6jEqOkbnXUo0JcpSa6/34IRp4L/hA3yQBwMAAAA="
)



def run_streamlit():
    """Display the map directly in the visitor's session."""
    import streamlit as st
    st.set_page_config(page_title="SCIS Hongqiao Campus Navigator", layout="wide", page_icon="🧭")
    st.markdown("""
    <style>
    [data-testid="stMainBlockContainer"], .block-container {
        padding:3.8rem 0 0 !important;
        max-width:100% !important;
    }
    [data-testid="stVerticalBlock"] { gap:0 !important }
    .block-container iframe[srcdoc] {
        display:block; width:100%; border:none;
        height:calc(100vh - 3.8rem) !important;
        height:calc(100dvh - 3.8rem) !important;
    }
    </style>
    """, unsafe_allow_html=True)
    page = build_html()
    if hasattr(st, "iframe"):
        st.iframe(page, height=800)
    else:
        from streamlit.components.v1 import html
        html(page, height=800, scrolling=False)


if __name__ == "__main__":
    import sys
    if "streamlit" in sys.modules:
        from streamlit.runtime.scriptrunner import get_script_run_ctx
        running_in_streamlit = get_script_run_ctx() is not None
    else:
        running_in_streamlit = False
    if running_in_streamlit:
        run_streamlit()
    else:
        main()
