# WMS Model Setup engine: builds the final WMS model from a post-delineation project.
# Runs in ArcGIS Pro's Python (arcgispro-py3): needs numpy, scipy, h5py, and arcpy or pyproj for projection.
# Usage: python wms_engine.py job.json result.json
# Progress lines on stdout: "@@PROGRESS <step> <label>"
import sys, os, json, math, shutil, uuid, difflib, time, heapq

FT = 3.28084
res = {"ok": False, "checks": [], "log": []}


def progress(step, label):
    print("@@PROGRESS %d %s" % (step, label), flush=True)


def check(state, label, note):
    res["checks"].append({"state": state, "label": label, "note": note})


def fail(msg):
    raise RuntimeError(msg)


def read_lines(p):
    return open(p, "rb").read().decode("latin-1").split("\r\n")


def stem(p):
    return os.path.splitext(p)[0]


# ---------------- geometry ----------------
def ring_area(r):
    a = 0.0
    for i in range(len(r) - 1):
        a += r[i][0] * r[i + 1][1] - r[i + 1][0] * r[i][1]
    if r and r[0] != r[-1]:
        a += r[-1][0] * r[0][1] - r[0][0] * r[-1][1]
    return abs(a) / 2.0


def clip_convex(subject, clip):
    """Sutherland-Hodgman: clip polygon `subject` by convex polygon `clip` (both lists of (x,y))."""
    # make clip counter-clockwise
    s = 0.0
    for i in range(len(clip)):
        x1, y1 = clip[i]; x2, y2 = clip[(i + 1) % len(clip)]
        s += x1 * y2 - x2 * y1
    if s < 0:
        clip = clip[::-1]
    out = list(subject)
    if out and out[0] == out[-1]:
        out = out[:-1]
    for i in range(len(clip)):
        if not out:
            break
        ax, ay = clip[i]; bx, by = clip[(i + 1) % len(clip)]
        inside = lambda p: (bx - ax) * (p[1] - ay) - (by - ay) * (p[0] - ax) >= 0
        def inter(p, q):
            x1, y1 = p; x2, y2 = q
            dx, dy = x2 - x1, y2 - y1
            den = (bx - ax) * dy - (by - ay) * dx
            if den == 0:
                return q
            t = ((bx - ax) * (ay - y1) - (by - ay) * (ax - x1)) / den
            return (x1 + t * dx, y1 + t * dy)
        inp = out; out = []
        for j in range(len(inp)):
            cur = inp[j]; prev = inp[j - 1]
            if inside(cur):
                if not inside(prev):
                    out.append(inter(prev, cur))
                out.append(cur)
            elif inside(prev):
                out.append(inter(prev, cur))
    return out


def parse_map(lines):
    nodes, arcs, polys, terms = {}, {}, [], {}
    i, n = 0, len(lines)
    while i < n:
        s = lines[i].strip()
        if s == "NODE":
            xy = lines[i + 1].split(); nid = int(lines[i + 2].split()[1]); nodes[nid] = (float(xy[1]), float(xy[2]))
            j = i + 3
            while lines[j].strip() != "END":
                t = lines[j].split()
                if t and t[0] == "TERM" and len(t) >= 3:
                    terms[nid] = t[2]
                j += 1
            i = j
        elif s == "ARC":
            j = i + 1; a = {"v": [], "stm": False}; aid = None
            while lines[j].strip() != "END":
                t = lines[j].split()
                if t and t[0] == "ID": aid = int(t[1])
                elif t and t[0] == "NODES": a["n1"], a["n2"] = int(t[1]), int(t[2])
                elif t and t[0] == "GSTM": a["stm"] = True
                elif t and t[0] == "ARCVERTICES":
                    for _ in range(int(t[1])):
                        j += 1; q = lines[j].split(); a["v"].append((float(q[0]), float(q[1])))
                j += 1
            arcs[aid] = a; i = j
        elif s == "POLYGON":
            j = i + 1; ids = []; name = None; tok = None
            while lines[j].strip() != "END":
                t = lines[j].split()
                if t and t[0] == "ARCS":
                    for _ in range(int(t[1])):
                        j += 1; ids.append(int(lines[j].strip()))
                elif t and t[0] == "POLYGONBASIN":
                    name = t[1]; tok = t
                j += 1
            if name: polys.append((name, ids, tok))
            i = j
        i += 1
    def pts(a): return [nodes[a["n1"]]] + a["v"] + [nodes[a["n2"]]]
    basins, tokens = {}, {}
    for name, ids, tok in polys:
        rem = list(ids); f = rem.pop(0); ring = pts(arcs[f]); st, end = arcs[f]["n1"], arcs[f]["n2"]; ok = True
        while rem:
            hit = None
            for x, aid in enumerate(rem):
                a = arcs[aid]
                if a["n1"] == end: ring += pts(a)[1:]; end = a["n2"]; hit = x; break
                if a["n2"] == end: ring += list(reversed(pts(a)))[1:]; end = a["n1"]; hit = x; break
            if hit is None: ok = False; break
            rem.pop(hit)
        if ok and end == st and (name not in basins or ring_area(ring) > ring_area(basins[name])):
            basins[name] = ring; tokens[name] = tok
    return nodes, arcs, basins, tokens, terms


def stream_paths(nodes, arcs, terms):
    """Shortest stream-arc path (m) from each outlet node to every other outlet node."""
    G = {}
    for a in arcs.values():
        if not a["stm"]: continue
        p = [nodes[a["n1"]]] + a["v"] + [nodes[a["n2"]]]
        d = sum(math.dist(p[k], p[k + 1]) for k in range(len(p) - 1))
        G.setdefault(a["n1"], []).append((a["n2"], d)); G.setdefault(a["n2"], []).append((a["n1"], d))
    out = {}
    for nid, name in terms.items():
        dist = {nid: 0.0}; pq = [(0.0, nid)]; hits = []
        while pq:
            d, u = heapq.heappop(pq)
            if d > dist.get(u, 1e30): continue
            if u != nid and u in terms: hits.append(d); continue
            for v, w in G.get(u, []):
                if d + w < dist.get(v, 1e30): dist[v] = d + w; heapq.heappush(pq, (d + w, v))
        out[name] = hits
    return out


def thiessen(basins, gages):
    import numpy as np
    from scipy.spatial import Voronoi
    P = np.array([[g["x"], g["y"]] for g in gages])
    cx, cy = P[:, 0].mean(), P[:, 1].mean()
    span = max(np.ptp(P[:, 0]), np.ptp(P[:, 1]), 1.0) * 100 + 1e6
    dummy = np.array([[cx - span, cy - span], [cx + span, cy - span], [cx + span, cy + span], [cx - span, cy + span]])
    V = Voronoi(np.vstack([P, dummy]))
    cells = []
    for i in range(len(gages)):
        reg = V.regions[V.point_region[i]]
        if not reg or -1 in reg: fail("Could not build the Thiessen cell for " + gages[i]["name"])
        cells.append([tuple(V.vertices[k]) for k in reg])
    W = {}
    for b, ring in basins.items():
        A = ring_area(ring); xs = [p[0] for p in ring]; ys = [p[1] for p in ring]
        bx0, bx1, by0, by1 = min(xs), max(xs), min(ys), max(ys)
        w = {}
        for i, c in enumerate(cells):
            cxs = [p[0] for p in c]; cys = [p[1] for p in c]
            if max(cxs) < bx0 or min(cxs) > bx1 or max(cys) < by0 or min(cys) > by1: continue
            part = clip_convex(ring, c)
            if len(part) >= 3:
                a = ring_area(part + [part[0]])
                if a > 1e-6 * A: w[gages[i]["name"]] = a
        s = sum(w.values())
        W[b] = {k: v / s for k, v in w.items()}
    return W


def project_points(rows, src_wkt, dst_wkt):
    if not src_wkt or src_wkt == dst_wkt:
        return [(r["x"], r["y"]) for r in rows], "same as project"
    try:
        import arcpy
        s = arcpy.SpatialReference(); s.loadFromString(src_wkt)
        d = arcpy.SpatialReference(); d.loadFromString(dst_wkt)
        if s.name == d.name:
            return [(r["x"], r["y"]) for r in rows], "same as project"
        out = []
        for r in rows:
            g = arcpy.PointGeometry(arcpy.Point(r["x"], r["y"]), s).projectAs(d)
            out.append((g.firstPoint.X, g.firstPoint.Y))
        return out, "%s to %s (arcpy)" % (s.name, d.name)
    except ImportError:
        from pyproj import CRS, Transformer
        t = Transformer.from_crs(CRS.from_wkt(src_wkt), CRS.from_wkt(dst_wkt), always_xy=True)
        return [t.transform(r["x"], r["y"]) for r in rows], "projected (pyproj)"


def S_(x):
    import numpy as np
    b = x.encode(); return np.array([b], dtype="S%d" % (len(b) + 1))


# ---------------- main ----------------
def main(job_path, out_path):
    import numpy as np, h5py
    job = json.load(open(job_path, encoding="utf-8"))
    wms = job["wmsPath"].strip().strip('"')
    base = stem(wms); name = os.path.basename(base)
    tre_p, map_p, sto_p = base + ".tre", base + ".map", base + ".sto"

    progress(1, "Reading the project files")
    for p in (wms, tre_p, map_p):
        if not os.path.exists(p): fail("File not found: " + p)
    tre = read_lines(tre_p); mp_raw = open(map_p, "rb").read().decode("latin-1"); mp = mp_raw.split("\r\n")
    if not mp_raw.endswith("ENDCOV\r\n"): fail("The .map does not end with a coverage; it may already have been changed.")
    if any(l.startswith("GAGECOVERAGE") for l in tre) or 'COVNAME "Rain Gage"' in mp_raw:
        fail("This project already has a Rain Gage coverage. Start from the model just after delineation.")
    with h5py.File(wms, "r") as f:
        wkt = f["Coordinate System"].attrs["WKT"][0]; wkt = wkt.decode() if isinstance(wkt, bytes) else str(wkt)
    nodes, arcs, basins, tokens, terms = parse_map(mp)
    if not basins: fail("No basin boundaries could be read from the .map.")
    # basin data from .tre
    cur = None; tv = {}
    for l in tre:
        t = l.split()
        if len(t) == 2 and t[0] == "BASIN": cur = t[1]
        elif t and cur and t[0] in ("BASINAREA", "BASINMAXFLOWDISTANCE", "HECLOSS1CRVNBR_LS"):
            tv.setdefault(cur, {}).setdefault(t[0], float(t[1]))
    bad_area = [b for b in basins if b in tv and abs(ring_area(basins[b]) / 1e6 - tv[b]["BASINAREA"]) > 0.01 * max(tv[b]["BASINAREA"], 0.01)]
    check("ok" if not bad_area else "warn", "Basin areas", "The area rebuilt from the .map boundaries matches BASINAREA for all %d basins." % len(basins) if not bad_area else "Area differs by more than 1%% for: %s" % ", ".join(bad_area))
    mfd_bad = [b for b in basins if b in tv and b in tokens and abs(float(tokens[b][4]) - tv[b]["BASINMAXFLOWDISTANCE"]) > 0.5]
    check("ok" if not mfd_bad else "warn", "Max flow path", "In metres and matching the .map for every basin." if not mfd_bad else "Differs from the .map for: " + ", ".join(mfd_bad))

    progress(2, "Rain gage coverage: placing %d gages" % len(job["st"]["rows"]))
    rows = [r for r in job["st"]["rows"] if r.get("x") is not None and r.get("d") is not None]
    if not rows: fail("No rain gages in the job.")
    prj = job["st"].get("prjWkt") or ""
    if not prj and all(abs(r["x"]) <= 180 and abs(r["y"]) <= 90 for r in rows):
        prj = 'GEOGCS["GCS_WGS_1984",DATUM["D_WGS_1984",SPHEROID["WGS_1984",6378137.0,298.257223563]],PRIMEM["Greenwich",0.0],UNIT["Degree",0.0174532925199433]]'
        res["log"].append("Gage coordinates look like degrees; assumed WGS 84.")
    xy, how = project_points(rows, prj, wkt)
    gages = [{"name": "Gage%d" % (i + 1), "code": r.get("n", ""), "x": x, "y": y, "depth": float(r["d"])} for i, (r, (x, y)) in enumerate(zip(rows, xy))]
    res["log"].append("Gage coordinates: " + how)

    progress(3, "Gage weights: Thiessen polygons")
    W = thiessen(basins, gages)
    worst = max(abs(sum(w.values()) - 1) for w in W.values())
    check("ok" if worst < 1e-9 else "bad", "Thiessen weights", "Weights sum to 1 for all %d basins; %d use more than one gage." % (len(W), sum(1 for w in W.values() if len(w) > 1)))
    top = {b: max(w.items(), key=lambda kv: kv[1])[0] for b, w in W.items()}
    REC = set(top.values())
    near = {}
    for b, ring in basins.items():
        cx = sum(p[0] for p in ring) / len(ring); cy = sum(p[1] for p in ring) / len(ring)
        near[b] = min(math.dist((cx, cy), (g["x"], g["y"])) for g in gages)
    far = [b for b, d in near.items() if d > 100000]
    if far: check("warn", "Gage distance", "The nearest gage is more than 100 km from: " + ", ".join(far) + ". Check the shapefile coordinates.")

    progress(4, "Curve Number")
    if job["cn"].get("mode") == "wms":
        CN = {b: tv.get(b, {}).get("HECLOSS1CRVNBR_LS", 0) for b in basins}
        src = "the CN already in the project"
    else:
        vals = job["cn"].get("values") or {}
        CN = {b: float(vals[b]["mean"]) for b in basins if b in vals}
        src = "Zonal Statistics on " + os.path.basename(job["cn"].get("raster", "") or "the raster")
    miss = [b for b in basins if not CN.get(b)]
    if miss: fail("No CN for: " + ", ".join(miss) + ". Run Zonal Statistics on the CN tab, or choose From WMS with CN set.")
    check("ok", "CN", "CN for all %d basins from %s." % (len(basins), src))

    progress(5, "Lag time: SCS equation")
    lag = {}
    for b in basins:
        L = tv[b]["BASINMAXFLOWDISTANCE"] * FT; Sx = 1000.0 / CN[b] - 10.0; y = float(tokens[b][9]) * 100.0
        if y <= 0: fail("Basin %s has zero slope in the .map." % b)
        lag[b] = L ** 0.8 * (Sx + 1) ** 0.7 / (1900.0 * math.sqrt(y))

    progress(6, "Units and reach lengths")
    paths = stream_paths(nodes, arcs, terms)
    # map basin -> its outlet combine name
    outlet = {}; cur = None
    for l in tre:
        t = l.split()
        if len(t) == 2 and t[0] == "BASIN": cur = t[1]
        elif t and t[0] == "OUTLETCOMBINENAME" and cur: outlet.setdefault(cur, t[1])
    reach_rows = []; reach_fix = {}; reach_warn = []
    cur = None
    for l in tre:
        t = l.split()
        if len(t) == 2 and t[0] == "BASIN": cur = t[1]
        elif t and t[0] == "RCRLNTH" and cur and float(t[1]) > 0 and cur not in reach_fix:
            raw = float(t[1]); cand = paths.get(outlet.get(cur, ""), [])
            m_ft = min(cand, key=lambda d: abs(d - raw / FT)) if cand else None
            m_m = min(cand, key=lambda d: abs(d - raw)) if cand else None
            rname = (outlet.get(cur, cur) or cur).replace("C", "R")
            if m_ft is not None and abs(m_ft - raw / FT) <= max(5.0, 0.01 * raw / FT):
                reach_fix[cur] = raw / FT; reach_rows.append({"name": rname, "was": round(raw, 1), "now": round(raw / FT, 1), "geom": round(m_ft, 1)})
            elif m_m is not None and abs(m_m - raw) <= max(5.0, 0.01 * raw):
                reach_fix[cur] = None
            else:
                reach_fix[cur] = None; reach_warn.append(rname)
    if reach_rows: check("fixed", "Reach lengths", "%d lengths were in feet and are now in metres; each matches the stream path in the .map within %.1f m." % (len(reach_rows), max(abs(r["now"] - r["geom"]) for r in reach_rows)))
    elif not reach_warn: check("ok", "Reach lengths", "Already in metres, or zero-length reaches only.")
    if reach_warn: check("warn", "Reach lengths", "Could not match these to a stream path, left unchanged: " + ", ".join(reach_warn))

    progress(7, "Writing the final model")
    dist = job.get("dist", "typeII-24hour")
    k = [i for i, l in enumerate(tre) if l.startswith("XYS ") and l.endswith('"%s"' % dist)]
    if not k: fail('The distribution "%s" is not in this project\'s curve library.' % dist)
    k = k[0]; xys_id = int(tre[k].split()[1]); curve = tre[k:k + 1 + int(tre[k].split()[2])]
    out, cur, cnt = [], None, {"pt": 0, "pr": 0, "cn": 0, "lag": 0}
    i = 0
    while i < len(tre):
        l = tre[i]; t = l.split()
        if len(t) == 2 and t[0] == "BASIN": cur = t[1]
        if l == "MT_HEC1TREEMODEL": l = "MT_HECHMSTREEMODEL"
        elif l == "JOBUNITS 0": l = "JOBUNITS 1"
        elif l == "HMSBASINSI 0": l = "HMSBASINSI 1"
        elif l == "HMSMETSI 0": l = "HMSMETSI 1"
        elif l == "HMSMETUH": l = "HMSMETUSERGAGE"
        elif l == "GAGES" and i + 1 < len(tre) and tre[i + 1] == "ENDGAGES":
            out += ["GAGES", 'GAGECOVERAGE "Rain Gage"']
            for g in gages:
                out += ["NAME " + g["name"], "RAINFALL %.8f" % g["depth"], "TOTSTORMSTATION 1"]
                out += (["TEMPDISTSTATION 1", "RECTYPE 2", "GAGESERIESINDEX %d" % xys_id] if g["name"] in REC else ["TEMPDISTSTATION 0", "RECTYPE 0"])
            out.append("ENDGAGES"); i += 2; continue
        elif l == "HECPTGAGEWEIGHTS 0" and cur in W:
            w = sorted(W[cur].items(), key=lambda kv: -kv[1]); out.append("HECPTGAGEWEIGHTS %d" % len(w)); out += ["2 %.8f %s" % (f, g) for g, f in w]; cnt["pt"] += 1; i += 1; continue
        elif l == "HECPRGAGEWEIGHTS 0" and cur in W:
            out += ["HECPRGAGEWEIGHTS 1", "1 1.00000000 %s" % top[cur]]; cnt["pr"] += 1; i += 1; continue
        elif t and t[0] == "HECLOSS1CRVNBR_LS" and cur in CN:
            l = "HECLOSS1CRVNBR_LS %.8f" % CN[cur]; cnt["cn"] += 1
        elif t and t[0] == "HECSCSTLAG" and cur in lag:
            l = "HECSCSTLAG %.8f" % lag[cur]; cnt["lag"] += 1
        elif t and t[0] in ("HECROUTEKINL", "RCRLNTH") and reach_fix.get(cur):
            l = "%s %.8f" % (t[0], reach_fix[cur])
        out.append(l); i += 1
    if not (cnt["pt"] == cnt["pr"] == cnt["cn"] == cnt["lag"] == len(basins)):
        fail("Unexpected tree layout: %s for %d basins." % (cnt, len(basins)))
    folder = os.path.join(os.path.dirname(os.path.dirname(wms)), "Final Model - " + name)
    if os.path.exists(folder): folder += time.strftime(" %Y-%m-%d %H%M%S")
    os.makedirs(folder)
    o_tre = os.path.join(folder, name + ".tre"); o_map = os.path.join(folder, name + ".map"); o_wms = os.path.join(folder, name + ".wms")
    open(o_tre, "wb").write("\r\n".join(out).encode("latin-1"))
    guid = str(uuid.uuid4())
    blk = ["BEGCOV", "COVGUID " + guid, 'COVNAME "Rain Gage"', "COVELEV 0.000000", "COVVISIBLE 1", "COVATTS 11"]
    for n_, g in enumerate(gages, 1):
        blk += ["POINT", "XY %.15f %.15f 0.000000000000000" % (g["x"], g["y"]), "ID %d" % n_]
        blk += (['RAINGAGEHEC "%s" %g 2 1 1' % (g["name"], g["depth"])] + curve if g["name"] in REC else ['RAINGAGEHEC "%s" %g 0 1 0' % (g["name"], g["depth"])])
        blk.append("END")
    blk += ["WKT " + wkt, "HORIZ_UNITS 2", "VERT_DATUM 0", "VERT_UNITS 2", "ENDCOV"]
    open(o_map, "wb").write((mp_raw + "\r\n".join(blk) + "\r\n").encode("latin-1"))
    if os.path.exists(sto_p): shutil.copy(sto_p, os.path.join(folder, name + ".sto"))
    shutil.copy(wms, o_wms)
    with h5py.File(o_wms, "r+") as f:
        md = f["Map Data"]; nn = int(md["Number"][0]) + 1
        c = md.create_group("Coverage%d" % nn); c.attrs["Grouptype"] = S_("Generic")
        for g in ["Arc Groups", "Arcs", "Nodes", "Polygons", "Vertices", "Points"]: c.create_group(g).attrs["Grouptype"] = S_("Generic")
        co = c.create_group("Coordinates"); co.attrs["Grouptype"] = S_("Coordinates")
        for kk, vv in [("HorizontalUnits", 2), ("Version", 2), ("VerticalDatum", 0), ("VerticalUnits", 2)]: co.attrs[kk] = np.array([vv], dtype="int32")
        co.attrs["WKT"] = S_(wkt)
        c.create_dataset("DefaultElev", data=np.array([0.0]))
        c.create_dataset("GUID", data=S_(guid), compression="gzip", chunks=(1,))
        used = [int(md[x]["Id"][0]) for x in md if x.startswith("Coverage") and "Id" in md[x]]
        c.create_dataset("Id", data=np.array([max(used) + 1], dtype="int32"))
        c.create_dataset("Name", data=S_("Rain Gage"), compression="gzip", chunks=(1,))
        c.create_dataset("ReadAs", data=S_("Coverage"), compression="gzip", chunks=(1,))
        c.create_dataset("Visible", data=np.array([1], dtype="int32"))
        p = c["Points"]; ng = len(gages)
        p.create_dataset("Id", data=np.arange(1, ng + 1, dtype="int32"), compression="gzip", chunks=(10,))
        p.create_dataset("X Locations", data=np.array([g["x"] for g in gages]), compression="gzip", chunks=(10,))
        p.create_dataset("Y Locations", data=np.array([g["y"] for g in gages]), compression="gzip", chunks=(10,))
        p.create_dataset("Z Locations", data=np.zeros(ng), compression="gzip", chunks=(10,))
        md["Number"][...] = nn
        o = f["ProjectData/1DHydrologicModel"]; kw = dict(compression=o.compression, chunks=o.chunks) if o.chunks else {}; at = dict(o.attrs)
        del f["ProjectData/1DHydrologicModel"]; d = f.create_dataset("ProjectData/1DHydrologicModel", data=S_("HEC HMS"), **kw)
        for kk, vv in at.items(): d.attrs[kk] = vv

    progress(8, "Verification")
    b2 = read_lines(o_tre)
    allowed = {"MT_HEC1TREEMODEL", "MT_HECHMSTREEMODEL", "JOBUNITS", "HMSBASINSI", "HMSMETSI", "HMSMETUH", "HMSMETUSERGAGE", "GAGES", "ENDGAGES", "GAGECOVERAGE", "NAME", "RAINFALL", "TOTSTORMSTATION", "TEMPDISTSTATION", "RECTYPE", "GAGESERIESINDEX", "HECPTGAGEWEIGHTS", "HECPRGAGEWEIGHTS", "2", "1", "HECLOSS1CRVNBR_LS", "HECSCSTLAG", "HECROUTEKINL", "RCRLNTH"}
    unexpected = set()
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, tre, b2, autojunk=False).get_opcodes():
        if op == "equal": continue
        for l in tre[i1:i2] + b2[j1:j2]:
            t = l.split()
            if t and t[0] not in allowed: unexpected.add(t[0])
    m2 = open(o_map, "rb").read()
    okmap = m2.startswith(mp_raw.encode("latin-1"))
    with h5py.File(o_wms, "r") as f:
        okwms = f["ProjectData/1DHydrologicModel"][0] == b"HEC HMS" and len(f["Map Data/Coverage%d" % nn]["Points/Id"]) == len(gages)
    check("ok" if not unexpected and okmap and okwms else "bad", "Only intended lines changed",
          "The .tre changed only in gage, weight, CN, lag, unit and reach-length lines; the original .map is unchanged with the Rain Gage coverage added; the .wms has the new coverage and the HEC-HMS model type." if not unexpected and okmap and okwms else "Unexpected changes: %s; map ok %s; wms ok %s" % (", ".join(sorted(unexpected)) or "none", okmap, okwms))
    cur = None; got = {}
    for l in b2:
        t = l.split()
        if len(t) == 2 and t[0] == "BASIN": cur = t[1]
        elif t and t[0] in ("HECSCSTLAG", "HECLOSS1CRVNBR_LS", "BASINMAXFLOWDISTANCE") and cur: got.setdefault(cur, {}).setdefault(t[0], float(t[1]))
    worst = max(abs(got[b]["BASINMAXFLOWDISTANCE"] * FT) ** 0.8 * (1000 / got[b]["HECLOSS1CRVNBR_LS"] - 9) ** 0.7 / (1900 * math.sqrt(float(tokens[b][9]) * 100)) - got[b]["HECSCSTLAG"] for b in basins)
    check("ok" if worst < 1e-6 else "bad", "Lag", "Every lag recomputed from the written L, Y and CN agrees (largest difference %.1e hr)." % worst)
    check("fixed", "Model type and units", "HEC-HMS, JOBUNITS 1, HMSBASINSI 1, HMSMETSI 1, User Gage Weighting.")
    check("warn", "Open in WMS", "Not opened yet. Check HEC Gage Weights for a basin with several gages and Compute Lag Time for one basin.")
    check("warn", "Loss, Transform and Routing", "Set by hand in WMS before exporting to HMS.")

    stations = {g["name"]: g for g in gages}
    res["basins"] = [{"name": b, "area": round(tv[b]["BASINAREA"], 3), "L": round(tv[b]["BASINMAXFLOWDISTANCE"], 1), "y": round(float(tokens[b][9]) * 100, 3),
                      "cn": round(CN[b], 3), "lag": round(lag[b], 4), "depth": round(sum(f * stations[g]["depth"] for g, f in W[b].items()), 2),
                      "gages": [[g, round(f, 4)] for g, f in sorted(W[b].items(), key=lambda kv: -kv[1])]} for b in sorted(basins, key=lambda s: (len(s), s))]
    res["reaches"] = reach_rows
    files = []
    for fn, what in [(name + ".wms", "Project, with the Rain Gage coverage and HEC-HMS model type"), (name + ".tre", "Gages, weights, CN, lag, SI units, reach lengths in metres"), (name + ".map", "Basins plus the Rain Gage coverage"), (name + ".sto", "Unchanged")]:
        fp = os.path.join(folder, fn)
        if os.path.exists(fp): files.append({"name": fn, "what": what, "bytes": os.path.getsize(fp)})
    open_items = any(c["state"] in ("warn", "bad") for c in res["checks"] if c["label"] not in ("Open in WMS", "Loss, Transform and Routing"))
    res["final"] = {"state": "open", "folder": folder, "wms": name + ".wms", "at": time.strftime("%d %b %Y %H:%M"), "files": files,
                    "note": "Built and verified on your PC." + (" Some checks need a look: see Verification." if open_items else "") + " Still to do in WMS: Loss, Transform and routing methods."}
    res["project"] = name; res["ok"] = True


if __name__ == "__main__":
    job_path, out_path = sys.argv[1], sys.argv[2]
    try:
        main(job_path, out_path)
    except Exception as e:
        res["error"] = str(e)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(res, f)
    print("@@DONE", flush=True)
