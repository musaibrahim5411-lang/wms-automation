#!/usr/bin/env python3
"""Write CN values into a WMS .tre file's HECLOSS1CRVNBR_LS fields.

Usage:
    python3 wms_write_cn_tre.py <project.tre> <cn_values.txt> [--dry-run]

cn_values.txt: tab/space-separated `basin_name  CN` per line.

Basin-block detection: walks BACKWARD from each HECLOSS1CRVNBR_LS
occurrence to the nearest preceding `BASIN <name>` line (robust
regardless of whether BASINUUID is present).
"""
import re
import sys
import shutil
import argparse


def load_cn_values(path):
    cn = {}
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            parts = line.split()
            if len(parts) != 2:
                raise ValueError(f"Bad line in cn_values file: {line!r}")
            name, val = parts
            cn[name] = float(val)
    return cn


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("tre_path")
    ap.add_argument("cn_values_path")
    ap.add_argument("--commit", action="store_true",
                     help="Actually write changes. Default is dry-run.")
    args = ap.parse_args()

    cn_values = load_cn_values(args.cn_values_path)

    with open(args.tre_path, encoding="utf-8", errors="replace") as f:
        lines = f.readlines()

    basin_re = re.compile(r"BASIN (\S+)")
    cn_re = re.compile(r"^(HECLOSS1CRVNBR_LS )([\d.]+)")

    changes = []
    used_basins = set()

    for idx, line in enumerate(lines):
        m = cn_re.match(line.strip())
        if not m:
            continue
        # walk backward to nearest preceding BASIN <name>
        basin_name = None
        for j in range(idx, -1, -1):
            bm = basin_re.match(lines[j].strip())
            if bm:
                basin_name = bm.group(1)
                break
        if basin_name is None:
            print(f"WARNING: line {idx+1} HECLOSS1CRVNBR_LS with no preceding BASIN found, skipping")
            continue

        if basin_name not in cn_values:
            print(f"WARNING: no CN value supplied for basin {basin_name} (line {idx+1}), leaving unchanged")
            continue

        old_val = m.group(2)
        new_val = f"{cn_values[basin_name]:.8f}"
        line_ending = "\r\n" if line.endswith("\r\n") else "\n"
        new_line = f"HECLOSS1CRVNBR_LS {new_val}{line_ending}"
        changes.append((idx, basin_name, old_val, new_val, new_line))
        used_basins.add(basin_name)

    unused = set(cn_values.keys()) - used_basins
    if unused:
        print(f"WARNING: CN values supplied but no matching basin found in .tre: {sorted(unused)}")

    print(f"\n{'DRY RUN' if not args.commit else 'COMMIT'}: {len(changes)} CN field(s) to update\n")
    print(f"{'Basin':<10} {'Old CN':>12} {'New CN':>12}")
    for idx, basin_name, old_val, new_val, _ in changes:
        print(f"{basin_name:<10} {old_val:>12} {new_val:>12}")

    if not args.commit:
        print("\nDry run only -- no file written. Re-run with --commit to write changes.")
        return

    backup_path = args.tre_path + ".backup_cn"
    shutil.copy2(args.tre_path, backup_path)
    print(f"\nBackup written to {backup_path}")

    for idx, basin_name, old_val, new_val, new_line in changes:
        lines[idx] = new_line

    with open(args.tre_path, "w", encoding="utf-8", newline="") as f:
        f.writelines(lines)

    print(f"Wrote {len(changes)} CN value(s) to {args.tre_path}")


if __name__ == "__main__":
    main()
