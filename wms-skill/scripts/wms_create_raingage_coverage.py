#!/usr/bin/env python3
"""Create a WMS "Rain Gage" coverage from scratch, writing all THREE
files together: .map (coverage geometry + RAINGAGEHEC + XYS curve),
.wms (HDF5 Coverage2 point geometry), and .tre (GAGES block +
per-basin HECPTGAGEWEIGHTS/HECPRGAGEWEIGHTS via Thiessen weights).

All formats CONFIRMED (2026-08-23) by diffing a real WMS-authored
save (user manually added a Rain Gage coverage in WMS's GUI from the
same 154-station shapefile, saved, uploaded before/after) -- nothing
in this script is guessed.

Usage:
    python3 wms_create_raingage_coverage.py \\
        --tre <project.tre> --map <project.map> --wms <project.wms> \\
        --stations <stations.json> --dry-run
    ... --commit

stations.json: list of {"name": ..., "x": ..., "y": ..., "depth": ...}
  in the project's UTM CRS and in the SAME ORDER you want GageN
  numbering to follow (GageN = 1-indexed position in this list --
  confirmed: this is shapefile record order in the reference project,
  but any consistent order works since gage names are looked up by
  name, not position, everywhere except this initial numbering).

After running --commit and reopening in WMS: per the skill's existing
Stage 4 notes, you still need to associate the coverage once (any
basin's "HEC Gage Weights" -> "Gages..." -> "Rain Gage Properties" ->
"Coverage:" combo -> select "Rain Gage" instead of <NONE> -> OK) for
gage names to display correctly, and ideally re-run WMS's own native
"Compute Gage Weights" for the authoritative final weights (this
script's computed Thiessen weights are a very close preview -- see
Stage 4 notes on ~0.00003 agreement -- but native compute is still
recommended as the source of truth). Toggling on "Rain Thiessen"
display (Display Options > Map) then draws the Thiessen polygons --
WMS computes and renders these live from the gage points, no separate
polygon geometry needs to be written anywhere.

.map coverage format (confirmed):
    BEGCOV
    COVGUID <new-uuid>
    COVNAME "Rain Gage"
    COVELEV 0.000000
    COVVISIBLE 1
    COVATTS 11
    POINT
    XY <x> <y> <z=0.0>
    ID <n, 1-indexed>
    RAINGAGEHEC "Gage<n>" <depth> 2 1 1
    XYS 2 241 "typeII-24hour"
    <time> <cum_fraction>       (241 pairs, standard SCS Type II 24hr
                                  curve -- reused verbatim from the
                                  XYS "typeII-24hour" block that lives
                                  in the .tre's predefined curve
                                  library, present in every WMS
                                  project's .tre near the top
                                  regardless of whether any coverage
                                  uses it yet)
    ...
    END                          (repeated once per gage, in order)
    WKT [b'<project WKT string>']
    HORIZ_UNITS 2
    VERT_DATUM 0
    VERT_UNITS 2
    ENDCOV

.wms HDF5 format (confirmed):
    Map Data/Coverage2/  (attrs: Grouptype=b'Generic')
        GUID: (1,) |S37 -- same GUID as .map's COVGUID for this coverage
        Id: (1,) int32 -- arbitrary unused internal id (pick unused)
        Name: (1,) |S -- b'Rain Gage'
        ReadAs: (1,) |S9 -- b'Coverage'
        Visible: (1,) int32 -- 1
        DefaultElev: (1,) float64 -- 0.0
        Points/
            Id: (154,) int32 -- 1..154
            X Locations: (154,) float64
            Y Locations: (154,) float64
            Z Locations: (154,) float64 -- all 0.0
        Arc Groups/, Arcs/, Coordinates/, Nodes/, Polygons/, Vertices/
            -- empty groups (point-only coverage, no arc/polygon geometry)
    Map Data/Number: incremented by 1 (e.g. [1] -> [2] for the 2nd coverage)

RAINGAGEHEC/XYS temporal-distribution data lives ONLY in .map, not
mirrored into .wms -- confirmed by full HDF5 tree diff against the
reference project (Coverage2 has no RAINGAGEHEC-related dataset
anywhere). This matches the same pattern as Coverage1 (Drainage):
.wms HDF5 stores raw point/arc/polygon geometry only; all attribute
data (POLYGONBASIN fields, RAINGAGEHEC, XYS curves) lives in .map text.
"""
import re
import sys
import json
import uuid
import shutil
import argparse


def find_typeII_curve(tre_path, map_path=None):
    """Extract the standard 'typeII-24hour' XYS curve (241 time/fraction
    pairs). CONFIRMED source: this predefined curve library lives in the
    .tre (near the top, alongside typeI-24hour/typeIA-24hour/etc.), NOT
    in the .map -- every WMS project ships this same curve regardless of
    whether any coverage uses it yet. A WMS-authored .map that already
    has a Rain Gage coverage also carries a copy per-gage-point (that's
    where this was first noticed), but the .tre copy is the reliable
    source to read from since it exists even before any coverage does."""
    for path in ([tre_path] + ([map_path] if map_path else [])):
        with open(path, encoding="utf-8", errors="replace") as f:
            lines = f.readlines()
        for i, l in enumerate(lines):
            if l.strip() == 'XYS 2 241 "typeII-24hour"':
                pairs = [lines[i + 1 + k].rstrip("\r\n") for k in range(241)]
                return pairs
    raise ValueError('Could not find XYS 2 241 "typeII-24hour" curve in .tre or .map')


def find_wkt_block(map_path, epsg=None):
    """A WKT line only appears in a .map for coverages that need one --
    confirmed the original pre-coverage .map in the reference project had
    NO WKT block anywhere (only the newly-created Rain Gage coverage got
    one), so this can't always be extracted from the target file itself.
    Prefer extracting from the file if present (byte-identical to what
    WMS itself would write); fall back to generating via pyproj from the
    given EPSG code, matching the confirmed WKT string's exact structure
    (PROJCS/GEOGCS/DATUM/... AUTHORITY[\"EPSG\",\"<code>\"]]) for the one
    UTM zone actually tested (32638)."""
    with open(map_path, encoding="utf-8", errors="replace") as f:
        content = f.read()
    m = re.search(r"(WKT \[.*?\])\r?\n", content)
    if m:
        return m.group(1)
    if epsg is None:
        raise ValueError("No WKT block found in .map and no --epsg given to generate one")
    from pyproj import CRS
    wkt = CRS.from_epsg(epsg).to_wkt(version="WKT1_GDAL")
    return f"WKT [b'{wkt}']"


def build_map_coverage_block(stations, curve_pairs, wkt_line, cov_guid):
    lines = [
        "BEGCOV",
        f"COVGUID {cov_guid}",
        'COVNAME "Rain Gage"',
        "COVELEV 0.000000",
        "COVVISIBLE 1",
        "COVATTS 11",
    ]
    for i, s in enumerate(stations):
        n = i + 1
        lines.append("POINT")
        lines.append(f"XY {s['x']:.15f} {s['y']:.15f} 0.000000000000000")
        lines.append(f"ID {n}")
        lines.append(f'RAINGAGEHEC "Gage{n}" {s["depth"]:g} 2 1 1')
        lines.append('XYS 2 241 "typeII-24hour"')
        lines.extend(curve_pairs)
        lines.append("END")
    lines.append(wkt_line)
    lines.append("HORIZ_UNITS 2")
    lines.append("VERT_DATUM 0")
    lines.append("VERT_UNITS 2")
    lines.append("ENDCOV")
    return lines


def write_map(tre_path, map_path, stations, out_path, commit, epsg=None):
    curve_pairs = find_typeII_curve(tre_path, map_path)
    wkt_line = find_wkt_block(map_path, epsg=epsg)
    cov_guid = str(uuid.uuid4())
    block_lines = build_map_coverage_block(stations, curve_pairs, wkt_line, cov_guid)

    print(f".map: appending Rain Gage coverage block "
          f"({len(stations)} points, GUID {cov_guid})")

    if not commit:
        print("  [dry-run] would append", len(block_lines), "lines to end of .map")
        return cov_guid

    with open(map_path, encoding="utf-8", errors="replace") as f:
        content = f.read()
    # Insert before the final ENDCOV isn't right -- this is a NEW coverage,
    # append as a new BEGCOV...ENDCOV block after existing content.
    addition = "\r\n".join(block_lines) + "\r\n"
    with open(out_path, "w", encoding="utf-8", newline="") as f:
        f.write(content)
        if not content.endswith("\n"):
            f.write("\r\n")
        f.write(addition)
    print(f"  Wrote to {out_path}")
    return cov_guid


def write_wms(wms_path, stations, cov_guid, out_path, commit):
    import h5py
    print(f".wms: adding Map Data/Coverage2 (point geometry only, "
          f"{len(stations)} points)")
    if not commit:
        print("  [dry-run] would create Map Data/Coverage2 group, "
              "increment Map Data/Number")
        return

    if wms_path != out_path:
        shutil.copy2(wms_path, out_path)
    else:
        backup = wms_path + ".backup_coverage"
        shutil.copy2(wms_path, backup)
        print(f"  Backup written to {backup}")
    with h5py.File(out_path, "r+") as f:
        md = f["Map Data"]
        existing_covs = [k for k in md.keys() if k.startswith("Coverage")]
        next_n = len(existing_covs) + 1
        cov_name = f"Coverage{next_n}"

        cov = md.create_group(cov_name)
        cov.attrs["Grouptype"] = [b"Generic"]
        cov.create_dataset("GUID", data=[cov_guid.encode()])
        # pick an unused internal id -- just offset from existing max
        existing_ids = []
        for k in existing_covs:
            existing_ids.append(int(md[k]["Id"][()][0]))
        new_id = max(existing_ids) + 1000  # arbitrary unused id, well clear of existing
        cov.create_dataset("Id", data=[new_id])
        cov.create_dataset("Name", data=[b"Rain Gage"])
        cov.create_dataset("ReadAs", data=[b"Coverage"])
        cov.create_dataset("Visible", data=[1])
        cov.create_dataset("DefaultElev", data=[0.0])
        for g in ["Arc Groups", "Arcs", "Coordinates", "Nodes", "Polygons", "Vertices"]:
            cov.create_group(g)

        pts = cov.create_group("Points")
        import numpy as np
        pts.create_dataset("Id", data=np.array([i + 1 for i in range(len(stations))], dtype="int32"))
        pts.create_dataset("X Locations", data=np.array([s["x"] for s in stations], dtype="float64"))
        pts.create_dataset("Y Locations", data=np.array([s["y"] for s in stations], dtype="float64"))
        pts.create_dataset("Z Locations", data=np.array([0.0] * len(stations), dtype="float64"))

        # update Map Data/Number
        num = md["Number"][()]
        del md["Number"]
        md.create_dataset("Number", data=[next_n])

    print(f"  Wrote to {out_path} (created {cov_name})")


def write_tre_gages_and_weights(tre_path, stations, weights, out_path, commit):
    """Reuses the confirmed GAGES + HECPTGAGEWEIGHTS format -- delegates
    to wms_write_gages_weights.py's logic if available, else inline."""
    try:
        from wms_write_gages_weights import build_gages_block
    except ImportError:
        def build_gages_block(stations):
            lines = ["GAGES", 'GAGECOVERAGE "Rain Gage"']
            for i, s in enumerate(stations):
                lines.append(f"NAME Gage{i+1}")
                lines.append(f"RAINFALL {s['depth']:.8f}")
                lines.append("TOTSTORMSTATION 1")
                lines.append("TEMPDISTSTATION 1")
                lines.append("RECTYPE 2")
                lines.append("GAGESERIESINDEX 2")
            lines.append("ENDGAGES")
            return lines

    print(f".tre: writing GAGES block ({len(stations)} gages)"
          + (f" + weights for {len(weights)} basin(s)" if weights else ""))
    if not commit:
        print("  [dry-run] would replace GAGES/ENDGAGES block"
              + (" and per-basin HECPTGAGEWEIGHTS" if weights else ""))
        return

    # Delegate the actual write to the existing confirmed writer if weights given
    if weights:
        import subprocess
        stations_tmp = out_path + ".stations_tmp.json"
        weights_tmp = out_path + ".weights_tmp.json"
        with open(stations_tmp, "w") as f:
            json.dump(stations, f)
        with open(weights_tmp, "w") as f:
            json.dump(weights, f)
        if tre_path != out_path:
            shutil.copy2(tre_path, out_path)
        subprocess.run([sys.executable, "wms_write_gages_weights.py",
                         out_path, stations_tmp, weights_tmp, "--commit"], check=True)
    else:
        # GAGES block only, no weights
        with open(tre_path, encoding="utf-8", errors="replace") as f:
            lines = f.readlines()
        gages_start = gages_end = None
        for idx, line in enumerate(lines):
            if line.strip() == "GAGES":
                gages_start = idx
            if line.strip() == "ENDGAGES" and gages_start is not None:
                gages_end = idx
                break
        new_lines = [l + "\r\n" for l in build_gages_block(stations)]
        lines[gages_start:gages_end + 1] = new_lines
        with open(out_path, "w", encoding="utf-8", newline="") as f:
            f.writelines(lines)
    print(f"  Wrote to {out_path}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tre", required=True)
    ap.add_argument("--map", required=True)
    ap.add_argument("--wms", required=True)
    ap.add_argument("--stations", required=True, help="stations.json")
    ap.add_argument("--weights", help="optional weights.json (basin -> {station: fraction}) "
                                       "for also writing HECPTGAGEWEIGHTS")
    ap.add_argument("--epsg", type=int, help="UTM EPSG code, needed only if .map has no WKT block yet")
    ap.add_argument("--commit", action="store_true")
    args = ap.parse_args()

    with open(args.stations) as f:
        stations = json.load(f)
    weights = None
    if args.weights:
        with open(args.weights) as f:
            weights = json.load(f)

    map_out = args.map if args.commit else args.map + ".dryrun"
    wms_out = args.wms if args.commit else args.wms + ".dryrun"
    tre_out = args.tre if args.commit else args.tre + ".dryrun"

    cov_guid = write_map(args.tre, args.map, stations, map_out, args.commit, epsg=args.epsg)
    write_wms(args.wms, stations, cov_guid, wms_out, args.commit)
    write_tre_gages_and_weights(args.tre, stations, weights, tre_out, args.commit)

    if not args.commit:
        print("\nDry run only -- no files written. Re-run with --commit to write changes.")
    else:
        print("\nDone. Reopen the project in WMS, associate the coverage "
              "(any basin's Rain Gage Properties -> Coverage: -> 'Rain Gage'), "
              "then run WMS's native Compute Gage Weights for final authoritative "
              "weights, then toggle on Rain Thiessen display.")


if __name__ == "__main__":
    main()
