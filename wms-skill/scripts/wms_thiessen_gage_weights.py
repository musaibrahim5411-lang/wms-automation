#!/usr/bin/env python3
"""Compute true Thiessen (Voronoi-polygon area-weighted) basin-to-gage
weights. Confirmed against real WMS native "Compute Gage Weights"
output on the reference reference project: computed
weights matched WMS's own to within ~0.00003 (e.g. basin 26B: computed
Gage10=0.68113520 vs WMS's 0.68116636).

Usage as a library:
    from wms_thiessen_gage_weights import compute_thiessen_weights
    weights = compute_thiessen_weights(basin_polys, stations)
    # -> {basin_name: {station_name: fraction, ...}, ...}

Method:
    1. Build a Voronoi tessellation of all gage points (scipy.spatial.Voronoi).
    2. Reconstruct infinite edge regions as finite polygons (standard
       "voronoi_finite_polygons_2d" pattern), clipped to a bounding box
       around all basins + margin.
    3. Intersect each basin polygon (from parse_map_geom.py) against
       every station's Voronoi cell; the area fraction of each
       intersection over the basin's total area is that station's
       weight for that basin.
    4. Normalize weights per basin to sum to 1.0 (corrects float
       rounding from the clip/intersection operations).

stations: list of {"name": ..., "x": ..., "y": ...} in the SAME CRS as
the basin polygons (project UTM meters -- reproject from the rainfall
shapefile's native CRS first if needed, e.g. via pyproj).
"""
import numpy as np
from scipy.spatial import Voronoi
from shapely.geometry import Polygon, box


def _voronoi_finite_polygons(vor, pts, radius=None):
    if radius is None:
        radius = (pts[:, 0].max() - pts[:, 0].min() +
                   pts[:, 1].max() - pts[:, 1].min())
    new_regions = []
    new_vertices = vor.vertices.tolist()
    center = pts.mean(axis=0)
    all_ridges = {}
    for (p1, p2), (v1, v2) in zip(vor.ridge_points, vor.ridge_vertices):
        all_ridges.setdefault(p1, []).append((p2, v1, v2))
        all_ridges.setdefault(p2, []).append((p1, v1, v2))
    for p1, region_idx in enumerate(vor.point_region):
        vertices = vor.regions[region_idx]
        if all(v >= 0 for v in vertices):
            new_regions.append(vertices)
            continue
        ridges = all_ridges[p1]
        new_region = [v for v in vertices if v >= 0]
        for p2, v1, v2 in ridges:
            if v2 < 0:
                v1, v2 = v2, v1
            if v1 >= 0:
                continue
            t = pts[p2] - pts[p1]
            t = t / np.linalg.norm(t)
            nrm = np.array([-t[1], t[0]])
            midpoint = pts[[p1, p2]].mean(axis=0)
            direction = np.sign(np.dot(midpoint - center, nrm)) * nrm
            far_point = vor.vertices[v2] + direction * radius
            new_region.append(len(new_vertices))
            new_vertices.append(far_point.tolist())
        vs = np.array([new_vertices[v] for v in new_region])
        c = vs.mean(axis=0)
        angles = np.arctan2(vs[:, 1] - c[1], vs[:, 0] - c[0])
        new_region = np.array(new_region)[np.argsort(angles)].tolist()
        new_regions.append(new_region)
    return new_regions, np.array(new_vertices)


def build_station_cells(stations, clip_bbox):
    pts = np.array([[s["x"], s["y"]] for s in stations])
    vor = Voronoi(pts)
    regions, vertices = _voronoi_finite_polygons(vor, pts)
    cells = {}
    for i, s in enumerate(stations):
        region = regions[i]
        poly_pts = [vertices[v] for v in region]
        cell = Polygon(poly_pts)
        if not cell.is_valid:
            cell = cell.buffer(0)
        cell = cell.intersection(clip_bbox)
        cells[s["name"]] = cell
    return cells


def compute_thiessen_weights(basin_polys, stations, margin=20000):
    all_x, all_y = [], []
    for poly in basin_polys.values():
        minx, miny, maxx, maxy = poly.bounds
        all_x += [minx, maxx]
        all_y += [miny, maxy]
    clip_bbox = box(min(all_x) - margin, min(all_y) - margin,
                     max(all_x) + margin, max(all_y) + margin)

    station_cells = build_station_cells(stations, clip_bbox)

    weights = {}
    for basin, bpoly in basin_polys.items():
        total_area = bpoly.area
        w = {}
        for sname, cell in station_cells.items():
            if not cell.is_valid or cell.is_empty:
                continue
            inter = bpoly.intersection(cell)
            if inter.is_empty:
                continue
            frac = inter.area / total_area
            if frac > 1e-6:
                w[sname] = frac
        wsum = sum(w.values())
        w = {k: v / wsum for k, v in w.items()}
        weights[basin] = w
    return weights


if __name__ == "__main__":
    import sys
    import json
    if len(sys.argv) != 4:
        print("Usage: python3 wms_thiessen_gage_weights.py <project.map> <stations.json> <out_weights.json>")
        print("  stations.json: list of {\"name\":..., \"x\":..., \"y\":...} in project CRS")
        sys.exit(1)
    from parse_map_geom import parse_basin_polygons
    map_path, stations_path, out_path = sys.argv[1:4]
    basin_polys = parse_basin_polygons(map_path)
    with open(stations_path) as f:
        stations = json.load(f)
    weights = compute_thiessen_weights(basin_polys, stations)
    with open(out_path, "w") as f:
        json.dump(weights, f, indent=2)
    for basin in sorted(weights):
        top = sorted(weights[basin].items(), key=lambda t: -t[1])[:3]
        print(basin, top)
