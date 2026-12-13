"""Small data adapter. Routes are calculated by the existing Python backend."""
import math

def build_model(graph, school):
    places = []
    for key, item in graph.nodes.items():
        places.append(dict(key=key, b=item['building'], f=item['level'],
                           name=item['name'], t=item['type'], xyz=item['coordinates']))
    planes = {}
    for k, b in school.items():
        if not (k.startswith('building') or k=='gate'):
            continue
        code = 'Gate' if k=='gate' else k[len('building'):]
        planes[code] = {lvl['name']: [lvl['floorPlane'][key] for key in ('minX','maxX','minY','maxY')]
                        for lvl in b['levels']}
    return {'nodes': places, 'planes': planes}

def route_request(api, graph, model, state, request):
    out = {"id":request['id']}
    try:
        points = model["nodes"]
        pair = [request["start"], request["end"]]
        if any(type(i) is not int or not 0 <= i < len(points) for i in pair):
            return dict(out, error="invalid")
        a,b = [points[i] for i in pair]
        if a['key']==b['key'] or a['t']!="classroom" or b['t']!="classroom":
            return dict(out, error="invalid")
        state["is_disabled"] = request.get("lift") is True
        lang = request.get("lang", "en")
        if lang in ("en", "zh", "fr"):
            state["language"] = lang

        # navigate() performs the original crowd check, accessibility logic and routing.
        path, _, summary, options = api["navigate"](
            graph, a["b"], a["name"], a["f"], b["b"], b["name"], b["f"])
        if not path:
            return dict(out, error="unreachable")
        if path[0]!=a["key"] or path[-1]!=b["key"]:
            return dict(out,error="service")
        index = {n['key']:i for i,n in enumerate(points)}
        cost = float(sum(graph.nodes[u]["neighbors"][v] for u,v in zip(path, path[1:])))
        if not math.isfinite(cost):
            return dict(out,error="service")
        return dict(out, path=[index[p] for p in path], cost=round(cost,2),
                    blocked="A-C Level 3 corridor blocked" in (summary or ""))
    except Exception:
        return dict(out, error="service")
