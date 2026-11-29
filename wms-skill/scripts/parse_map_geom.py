#!/usr/bin/env python3
"""Reconstruct basin polygons from a WMS .map file's ARC/NODE/POLYGON
blocks. Confirmed working on the reference reference
project -- reconstructed area for basin 16B (26,066,810.5 m2) matched
the .map file's own stored POLYGONBASIN area token (26.06698 km2)
almost exactly.

Usage as a library:
    from parse_map_geom import parse_basin_polygons
    basin_polys = parse_basin_polygons("project.map")
    # -> {basin_name: shapely.Polygon}

Format (confirmed by direct inspection, not guessed):
    NODE
    XY <x> <y> <z>
    ID <node_id>
    ...
    END

    ARC
    ID <arc_id>
    NODES <node1_id> <node2_id>
    ARCVERTICES <n>
    <x> <y> <z>            (repeated n times, intermediate vertices
                             between node1 and node2, in order)
    ...
    END

    POLYGON
    ARCS <n>
    <arc_id>                (repeated n times, one per line)
    ...
    ID <polygon_id>
    JOINID 0
    BOUND
    POLYGONBASIN <basin_name> <area> ... <centroid_x> <centroid_y> ...
    END

Arc chaining: a polygon's boundary arcs don't come in ring order or
consistent direction -- chain them by matching NODES endpoints
(node2 of one arc == node1 or node2 of the next), reversing an arc's
point list when matched tail-to-tail. A closed ring returns to its
starting node.
"""
import pickle
from shapely.geometry import Polygon
from shapely.validation import make_valid


def parse_nodes_and_arcs(map_path):
    with open(map_path, encoding="utf-8", errors="replace") as f:
        lines = f.readlines()
    lines = [l.rstrip("\r\n") for l in lines]
    n = len(lines)

    nodes = {}
    i = 0
    while i < n:
        if lines[i].strip() == "NODE":
            xy_line = lines[i+1].strip()
            parts = xy_line.split()
            x, y = float(parts[1]), float(parts[2])
            id_line = lines[i+2].strip()
            node_id = int(id_line.split()[1])
            nodes[node_id] = (x, y)
            i += 3
            while lines[i].strip() != "END":
                i += 1
            i += 1
        else:
            i += 1

    arcs = {}
    i = 0
    while i < n:
        if lines[i].strip() == "ARC":
            j = i + 1
            arc_id = None
            n1 = n2 = None
            verts = []
            while lines[j].strip() != "END":
                tok = lines[j].strip().split()
                if not tok:
                    j += 1
                    continue
                if tok[0] == "ID":
                    arc_id = int(tok[1])
                elif tok[0] == "NODES":
                    n1, n2 = int(tok[1]), int(tok[2])
                elif tok[0] == "ARCVERTICES":
                    vcount = int(tok[1])
                    for k in range(vcount):
                        j += 1
                        vparts = lines[j].strip().split()
                        verts.append((float(vparts[0]), float(vparts[1])))
                j += 1
            arcs[arc_id] = {"n1": n1, "n2": n2, "verts": verts}
            i = j + 1
        else:
            i += 1

    return nodes, arcs


def parse_polygons(map_path):
    """Returns list of {"basin": name, "arc_ids": [...]}"""
    with open(map_path, encoding="utf-8", errors="replace") as f:
        lines = f.readlines()
    lines = [l.rstrip("\r\n") for l in lines]
    n = len(lines)

    polygons = []
    i = 0
    while i < n:
        if lines[i].strip() == "POLYGON":
            j = i + 1
            arc_ids = []
            basin_name = None
            while lines[j].strip() != "END":
                tok = lines[j].strip().split()
                if not tok:
                    j += 1
                    continue
                if tok[0] == "ARCS":
                    acount = int(tok[1])
                    for k in range(acount):
                        j += 1
                        arc_ids.append(int(lines[j].strip()))
                elif tok[0] == "POLYGONBASIN":
                    basin_name = tok[1]
                j += 1
            if basin_name:
                polygons.append({"basin": basin_name, "arc_ids": arc_ids})
            i = j + 1
        else:
            i += 1
    return polygons


def build_ring(arc_ids, nodes, arcs):
    """Chain arcs (by node connectivity) into a single closed ring."""
    def arc_points(arc_id):
        a = arcs[arc_id]
        pts = [nodes[a["n1"]]] + a["verts"] + [nodes[a["n2"]]]
        return pts, a["n1"], a["n2"]

    remaining = list(arc_ids)
    first_id = remaining.pop(0)
    pts, start_node, end_node = arc_points(first_id)
    ring = list(pts)
    current_end = end_node

    while remaining:
        found = False
        for idx, aid in enumerate(remaining):
            pts, n1, n2 = arc_points(aid)
            if n1 == current_end:
                ring.extend(pts[1:])
                current_end = n2
                remaining.pop(idx)
                found = True
                break
            elif n2 == current_end:
                pts_rev = list(reversed(pts))
                ring.extend(pts_rev[1:])
                current_end = n1
                remaining.pop(idx)
                found = True
                break
        if not found:
            return None, f"Could not chain arc after node {current_end}, remaining={remaining}"
    if current_end != start_node:
        return None, f"Ring not closed: start={start_node} end={current_end}"
    return ring, None


def parse_basin_polygons(map_path):
    """Main entry point: returns {basin_name: shapely.Polygon}"""
    nodes, arcs = parse_nodes_and_arcs(map_path)
    polygons = parse_polygons(map_path)

    basin_polys = {}
    for p in polygons:
        ring, err = build_ring(p["arc_ids"], nodes, arcs)
        if err:
            print(f"WARNING: basin {p['basin']}: {err}")
            continue
        poly = Polygon(ring)
        if not poly.is_valid:
            poly = make_valid(poly)
        basin_polys[p["basin"]] = poly
    return basin_polys


if __name__ == "__main__":
    import sys
    if len(sys.argv) != 2:
        print("Usage: python3 parse_map_geom.py <project.map>")
        sys.exit(1)
    polys = parse_basin_polygons(sys.argv[1])
    for name, poly in sorted(polys.items()):
        print(f"{name}: area={poly.area:.1f} m2, valid={poly.is_valid}")
