"""SCIS routing engine. Edit campus.json to change places, paths or weights.

For each starting place we calculate a shortest-path tree. The browser uses
that tree to trace any requested route without a server or an API key.
"""
import heapq
import json
import math
from pathlib import Path

HERE = Path(__file__).resolve().parent


def load_map(path=HERE / "campus.json"):
    """Validate the readable campus data before making a web version."""
    campus = json.loads(Path(path).read_text(encoding="utf-8"))
    locations = campus["locations"]
    for key, loc in locations.items():
        if loc["floor"] not in campus["planes"][loc["building"]]:
            raise ValueError(f"Unknown floor for {key}")
        if loc["kind"] not in {"classroom", "stair", "elevator", "corridor"}:
            raise ValueError(f"Check the kind for {key}")
        if len(loc["coordinates"]) != 3 or not all(map(math.isfinite, loc["coordinates"])):
            raise ValueError(f"Check coordinates for {key}")
        for neighbor, weight in loc["neighbors"].items():
            if neighbor not in locations or not math.isfinite(weight) or weight < 0:
                raise ValueError(f"Check the connection from {key} to {neighbor}")
    return campus


def blocked(place, use_elevator, avoid_bridge):
    """Apply the two controls from the SCIS planner."""
    if place["kind"] == "elevator" and not use_elevator:
        return True
    if use_elevator and place["building"] == "B" and place["kind"] == "stair":
        return True
    return (avoid_bridge and place["kind"] == "corridor" and
            place["floor"] == "level3" and
            place["name"].startswith(("connectToBuildingA", "connectToBuildingC")))


def shortest_paths(locations, start, use_elevator=False, avoid_bridge=False):
    """Dijkstra's algorithm. Weights include the original costs for changing floors."""
    costs = {start: 0.0}
    previous = {}
    queue = [(0.0, 0, start)]
    while queue:
        cost, _, key = heapq.heappop(queue)
        if cost != costs[key] or blocked(locations[key], use_elevator, avoid_bridge):
            continue
        for neighbor, weight in locations[key]["neighbors"].items():
            new_cost = cost + weight
            if new_cost < costs.get(neighbor, math.inf):
                costs[neighbor] = new_cost
                previous[neighbor] = key
                # For equal-length choices keep the original graph's tie ordering.
                rank = locations[neighbor].get("tie_break", len(locations))
                heapq.heappush(queue, (new_cost, rank, neighbor))
    return costs, previous


def find_route(campus, start, end, use_elevator=False, avoid_bridge=False):
    """Return ordered location IDs and total weight, or an empty path if disconnected."""
    costs, previous = shortest_paths(campus["locations"], start, use_elevator, avoid_bridge)
    if end not in costs:
        return [], math.inf
    path = [end]
    while path[-1] != start:
        path.append(previous[path[-1]])
    return path[::-1], costs[end]


def web_data(campus):
    """Build the four tables for offline routing, with integer IDs for compactness."""
    locations = campus["locations"]
    keys = list(locations)
    index = {key: i for i, key in enumerate(keys)}
    nodes = [
        dict(key=key, b=loc["building"], f=loc["floor"], name=loc["name"],
             t=loc["kind"], xyz=loc["coordinates"])
        for key, loc in locations.items()
    ]
    places = [key for key in keys if locations[key]["kind"] == "classroom"]
    modes = []
    for avoid_bridge in (False, True):
        for use_elevator in (False, True):
            tables = {}
            for start in places:
                costs, prev = shortest_paths(locations, start, use_elevator, avoid_bridge)
                parents = [index.get(prev.get(key), -1) for key in keys]
                weights = {index[end]: round(costs[end], 2) for end in places
                           if end != start and end in costs}
                tables[index[start]] = [parents, weights]
            modes.append(tables)
    return {"nodes": nodes, "planes": campus["planes"], "routes": modes}


def route_script(campus):
    payload = json.dumps(web_data(campus), separators=(",", ":"), allow_nan=False)
    return "window.SCIS_MAP=" + payload.replace("<", r"\u003c") + ";\n"


if __name__ == "__main__":
    sample = load_map()
    gate = next(key for key, x in sample["locations"].items() if x["name"] == "Main Gate")
    room = next(key for key, x in sample["locations"].items() if x["name"] == "C219")
    for key in find_route(sample, gate, room)[0]:
        print(key)
