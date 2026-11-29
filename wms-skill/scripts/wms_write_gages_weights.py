#!/usr/bin/env python3
"""Write GAGES block + per-basin HECPTGAGEWEIGHTS/HECPRGAGEWEIGHTS into a
WMS .tre file. Format confirmed directly from a real WMS-authored .tre
(user manually added Rain Gage coverage in WMS, saved, uploaded for diff).

Usage:
    python3 wms_write_gages_weights.py <project.tre> <stations.json> <weights.json> [--commit]

stations.json: list of {"name": ..., "depth": ...} in shapefile record order
  (GageN = 1-indexed position in this list -- confirmed: Gage10=="41114",
  Gage14=="A123", Gage23=="ASRM00320_A112" match real WMS output exactly).

weights.json: {basin_name: {station_name: fraction, ...}, ...}

Confirmed GAGES block format:
    GAGES
    GAGECOVERAGE "Rain Gage"
    NAME Gage1
    RAINFALL <depth:.8f>
    TOTSTORMSTATION 1
    TEMPDISTSTATION 1
    RECTYPE 2
    GAGESERIESINDEX 2
    ... (repeated per gage, in shapefile record order)
    ENDGAGES

Confirmed HECPTGAGEWEIGHTS format (from skill, verified against real file):
    HECPTGAGEWEIGHTS <N>
    2 <weight:.8f> <gage_name>   (repeated N times, sorted descending by weight)
    HECPRGAGEWEIGHTS 1
    1 1.00000000 <top_weight_gage_name>

Also resets HECAVEPRECIP to 0.0 for basins receiving gage weights, matching
the observed pattern in the real WMS-authored file (HECAVEPRECIP stays 0
whenever HECPTGAGEWEIGHTS is populated -- WMS computes precip from gage
weights + RAINFALL at run time, not from the basin-average field).
"""
import re
import sys
import json
import shutil
import argparse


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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("tre_path")
    ap.add_argument("stations_json")
    ap.add_argument("weights_json")
    ap.add_argument("--commit", action="store_true")
    args = ap.parse_args()

    with open(args.stations_json) as f:
        stations = json.load(f)
    with open(args.weights_json) as f:
        weights = json.load(f)

    station_to_gage = {s["name"]: f"Gage{i+1}" for i, s in enumerate(stations)}

    with open(args.tre_path, encoding="utf-8", errors="replace") as f:
        lines = f.readlines()

    # --- find and replace GAGES...ENDGAGES block ---
    gages_start = None
    gages_end = None
    for idx, line in enumerate(lines):
        if line.strip() == "GAGES":
            gages_start = idx
        if line.strip() == "ENDGAGES" and gages_start is not None:
            gages_end = idx
            break
    if gages_start is None or gages_end is None:
        print("ERROR: could not find GAGES/ENDGAGES block")
        sys.exit(1)

    new_gages_lines = build_gages_block(stations)
    new_gages_lines = [l + "\r\n" for l in new_gages_lines]

    print(f"GAGES block: replacing lines {gages_start+1}-{gages_end+1} "
          f"({gages_end-gages_start+1} lines) with {len(new_gages_lines)} lines "
          f"({len(stations)} gages)")

    # --- find HECPTGAGEWEIGHTS/HECPRGAGEWEIGHTS per basin, build replacement ---
    basin_re = re.compile(r"BASIN (\S+)")
    pt_re = re.compile(r"^HECPTGAGEWEIGHTS (\d+)")
    precip_re = re.compile(r"^HECAVEPRECIP ([\d.]+)")

    weight_changes = []  # (pt_idx, pr_idx, basin_name, new_pt_lines, new_pr_lines)
    precip_resets = []   # (idx, basin_name)

    for idx, line in enumerate(lines):
        m = pt_re.match(line.strip())
        if not m:
            continue
        basin_name = None
        for j in range(idx, -1, -1):
            bm = basin_re.match(lines[j].strip())
            if bm:
                basin_name = bm.group(1)
                break
        if basin_name is None or basin_name not in weights:
            continue

        old_n = int(m.group(1))
        pr_idx = idx + 1 + old_n  # HECPRGAGEWEIGHTS line, right after old weight lines
        if not lines[pr_idx].strip().startswith("HECPRGAGEWEIGHTS"):
            print(f"WARNING: unexpected structure near basin {basin_name} line {idx+1}, skipping")
            continue

        w = weights[basin_name]
        sorted_w = sorted(w.items(), key=lambda t: -t[1])
        n = len(sorted_w)
        pt_new = [f"HECPTGAGEWEIGHTS {n}\r\n"]
        for sname, frac in sorted_w:
            gname = station_to_gage[sname]
            pt_new.append(f"2 {frac:.8f} {gname}\r\n")
        top_gage = station_to_gage[sorted_w[0][0]]
        pr_new = [f"HECPRGAGEWEIGHTS 1\r\n", f"1 1.00000000 {top_gage}\r\n"]

        weight_changes.append((idx, pr_idx, basin_name, pt_new, pr_new))

        # find HECAVEPRECIP for this basin (search backward a bit, it's just before)
        for j in range(idx, max(idx-10, -1), -1):
            pm = precip_re.match(lines[j].strip())
            if pm:
                precip_resets.append((j, basin_name))
                break

    print(f"\nBasins to update weights: {len(weight_changes)}")
    for idx, pr_idx, basin_name, pt_new, pr_new in weight_changes:
        print(f"  {basin_name}: {len(pt_new)-1} gage(s) -> " +
              ", ".join(l.split()[2] + ":" + l.split()[1] for l in pt_new[1:]))

    if not args.commit:
        print("\nDry run only -- no file written. Re-run with --commit to write changes.")
        return

    backup_path = args.tre_path + ".backup_gages"
    shutil.copy2(args.tre_path, backup_path)
    print(f"\nBackup written to {backup_path}")

    # Apply changes from bottom of file to top, so earlier indices stay valid
    all_ops = []
    # weight block replacements: replace old HECPTGAGEWEIGHTS..HECPRGAGEWEIGHTS+1 lines
    for idx, pr_idx, basin_name, pt_new, pr_new in weight_changes:
        all_ops.append(("weights", idx, pr_idx, pt_new + pr_new))
    for idx, basin_name in precip_resets:
        all_ops.append(("precip", idx, idx, ["HECAVEPRECIP 0.00000000\r\n"]))
    all_ops.append(("gages", gages_start, gages_end, new_gages_lines))

    all_ops.sort(key=lambda op: -op[1])  # bottom to top

    for kind, start, end, new_lines in all_ops:
        lines[start:end+1] = new_lines

    with open(args.tre_path, "w", encoding="utf-8", newline="") as f:
        f.writelines(lines)

    print(f"Wrote GAGES block ({len(stations)} gages) and weights for {len(weight_changes)} basin(s)")


if __name__ == "__main__":
    main()
