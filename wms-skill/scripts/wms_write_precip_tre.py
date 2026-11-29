#!/usr/bin/env python3
"""Write average precipitation values into a WMS .tre file's HECAVEPRECIP fields.

Usage:
    python3 wms_write_precip_tre.py <project.tre> <precip_values.txt> [--commit]

precip_values.txt: tab/space-separated `basin_name  depth_mm` per line.

Same safe pattern as CN/Lag writers: only overwrites existing HECAVEPRECIP
placeholder fields, backward-walk from field to nearest preceding BASIN.
"""
import re
import sys
import shutil
import argparse


def load_values(path):
    vals = {}
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            parts = line.split()
            if len(parts) != 2:
                raise ValueError(f"Bad line in values file: {line!r}")
            name, val = parts
            vals[name] = float(val)
    return vals


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("tre_path")
    ap.add_argument("values_path")
    ap.add_argument("--commit", action="store_true")
    args = ap.parse_args()

    precip_values = load_values(args.values_path)

    with open(args.tre_path, encoding="utf-8", errors="replace") as f:
        lines = f.readlines()

    basin_re = re.compile(r"BASIN (\S+)")
    precip_re = re.compile(r"^(HECAVEPRECIP )([\d.]+)")

    changes = []
    used_basins = set()

    for idx, line in enumerate(lines):
        m = precip_re.match(line.strip())
        if not m:
            continue
        basin_name = None
        for j in range(idx, -1, -1):
            bm = basin_re.match(lines[j].strip())
            if bm:
                basin_name = bm.group(1)
                break
        if basin_name is None:
            print(f"WARNING: line {idx+1} HECAVEPRECIP with no preceding BASIN found, skipping")
            continue

        if basin_name not in precip_values:
            print(f"WARNING: no precip value supplied for basin {basin_name} (line {idx+1}), leaving unchanged")
            continue

        old_val = m.group(2)
        new_val = f"{precip_values[basin_name]:.8f}"
        line_ending = "\r\n" if line.endswith("\r\n") else "\n"
        new_line = f"HECAVEPRECIP {new_val}{line_ending}"
        changes.append((idx, basin_name, old_val, new_val, new_line))
        used_basins.add(basin_name)

    unused = set(precip_values.keys()) - used_basins
    if unused:
        print(f"WARNING: precip values supplied but no matching basin found: {sorted(unused)}")

    print(f"\n{'DRY RUN' if not args.commit else 'COMMIT'}: {len(changes)} HECAVEPRECIP field(s) to update\n")
    print(f"{'Basin':<10} {'Old':>12} {'New(mm)':>14}")
    for idx, basin_name, old_val, new_val, _ in changes:
        print(f"{basin_name:<10} {old_val:>12} {new_val:>14}")

    if not args.commit:
        print("\nDry run only -- no file written. Re-run with --commit to write changes.")
        return

    backup_path = args.tre_path + ".backup_precip"
    shutil.copy2(args.tre_path, backup_path)
    print(f"\nBackup written to {backup_path}")

    for idx, basin_name, old_val, new_val, new_line in changes:
        lines[idx] = new_line

    with open(args.tre_path, "w", encoding="utf-8", newline="") as f:
        f.writelines(lines)

    print(f"Wrote {len(changes)} precip value(s) to {args.tre_path}")


if __name__ == "__main__":
    main()
