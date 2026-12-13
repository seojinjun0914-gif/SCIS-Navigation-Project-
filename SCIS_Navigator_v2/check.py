"""Run this after changes to campus.json. No test framework needed."""
from routing import load_map, web_data


def check():
    campus = load_map()
    data = web_data(campus)
    places = [i for i, n in enumerate(data["nodes"]) if n["t"] == "classroom"]
    records = list(campus["locations"].values())
    keys = list(campus["locations"])
    count = 0
    for mode, tables in enumerate(data["routes"]):
        for src in places:
            parents, distances = tables[src]
            for end in places:
                if end == src:
                    continue
                assert end in distances, f"No path from {keys[src]} to {keys[end]}"
                cost = 0.0
                visited = set()
                current = end
                while current != src:
                    assert current >= 0 and current not in visited
                    visited.add(current)
                    n = records[current]
                    if mode & 1:
                        assert n["building"] != "B" or n["kind"] != "stair"
                    else:
                        assert n["kind"] != "elevator"
                    if mode & 2:
                        assert not (n["floor"] == "level3" and
                                    n["name"].startswith(("connectToBuildingA", "connectToBuildingC")))
                    prev = parents[current]
                    assert prev >= 0
                    cost += records[prev]["neighbors"][keys[current]]
                    current = prev
                assert abs(round(cost, 2) - distances[end]) < 0.011
                count += 1
    print(f"{len(places)} locations and {count:,} route settings passed.")


if __name__ == "__main__":
    check()
