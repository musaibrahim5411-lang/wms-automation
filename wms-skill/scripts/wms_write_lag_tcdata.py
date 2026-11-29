#!/usr/bin/env python3
"""Write SCS Lag Time values into a WMS .tre file's HECSCSTLAG fields.

Usage:
    python3 wms_write_lag_tcdata.py <project.tre> <lag_values.txt> [--commit]

lag_values.txt: tab/space-separated `basin_name  Lag_hours` per line.

Only touches HECSCSTLAG lines (modeling section, same safe pattern as
CN write) -- does NOT insert TCDATA topology-tree blocks (format not
yet confirmed for this project).

Basin-block detection: walks BACKWARD from each HECSCSTLAG occurrence
to the nearest preceding `BASIN <name>` line.
"""
import re
import sys
import shutil
import argparse


def load_lag_values(path):
    lag = {}
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            parts = line.split()
            if len(parts) != 2:
                raise ValueError(f"Bad line in lag_values file: {line!r}")
            name, val = parts
            lag[name] = float(val)
    return lag


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("tre_path")
    ap.add_argument("lag_values_path")
    ap.add_argument("--commit", action="store_true",
                     help="Actually write changes. Default is dry-run.")
    args = ap.parse_args()

    lag_values = load_lag_values(args.lag_values_path)

    with open(args.tre_path, encoding="utf-8", errors="replace") as f:
        lines = f.readlines()

    basin_re = re.compile(r"BASIN (\S+)")
    lag_re = re.compile(r"^(HECSCSTLAG )([\d.]+)")

    changes = []
    used_basins = set()

    for idx, line in enumerate(lines):
        m = lag_re.match(line.strip())
        if not m:
            continue
        basin_name = None
        for j in range(idx, -1, -1):
            bm = basin_re.match(lines[j].strip())
            if bm:
                basin_name = bm.group(1)
                break
        if basin_name is None:
            print(f"WARNING: line {idx+1} HECSCSTLAG with no preceding BASIN found, skipping")
            continue

        if basin_name not in lag_values:
            print(f"WARNING: no Lag value supplied for basin {basin_name} (line {idx+1}), leaving unchanged")
            continue

        old_val = m.group(2)
        new_val = f"{lag_values[basin_name]:.8f}"
        line_ending = "\r\n" if line.endswith("\r\n") else "\n"
        new_line = f"HECSCSTLAG {new_val}{line_ending}"
        changes.append((idx, basin_name, old_val, new_val, new_line))
        used_basins.add(basin_name)

    unused = set(lag_values.keys()) - used_basins
    if unused:
        print(f"WARNING: Lag values supplied but no matching basin found in .tre: {sorted(unused)}")

    print(f"\n{'DRY RUN' if not args.commit else 'COMMIT'}: {len(changes)} Lag field(s) to update\n")
    print(f"{'Basin':<10} {'Old Lag':>12} {'New Lag(hr)':>14}")
    for idx, basin_name, old_val, new_val, _ in changes:
        print(f"{basin_name:<10} {old_val:>12} {new_val:>14}")

    if not args.commit:
        print("\nDry run only -- no file written. Re-run with --commit to write changes.")
        return

    backup_path = args.tre_path + ".backup_lag"
    shutil.copy2(args.tre_path, backup_path)
    print(f"\nBackup written to {backup_path}")

    for idx, basin_name, old_val, new_val, new_line in changes:
        lines[idx] = new_line

    with open(args.tre_path, "w", encoding="utf-8", newline="") as f:
        f.writelines(lines)

    print(f"Wrote {len(changes)} Lag value(s) to {args.tre_path}")


if __name__ == "__main__":
    main()
