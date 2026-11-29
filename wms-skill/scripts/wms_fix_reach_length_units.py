#!/usr/bin/env python3
"""Fix WMS's known metric-switch bug: HECROUTEKINL/RCRLNTH reach length
fields stay in feet after switching a project to SI units (HMSBASINSI 1
/ HMSMETSI 1) -- WMS relabels the dialog column "(m)" without actually
recalculating the stored number. Divide every non-zero value by
3.28084 to get true meters. Zero-length placeholder reaches are left
untouched.

Usage:
    python3 wms_fix_reach_length_units.py <project.tre> [--commit]

Only runs the fix if HMSBASINSI 1 or HMSMETSI 1 is present in the
.tre -- refuses (prints a note) on an imperial-units project, since
the bug only applies after a metric switch.
"""
import re
import sys
import shutil
import argparse

FT_PER_M = 3.28084


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("tre_path")
    ap.add_argument("--commit", action="store_true")
    args = ap.parse_args()

    with open(args.tre_path, encoding="utf-8", errors="replace") as f:
        lines = f.readlines()

    content = "".join(lines)
    si_on = ("HMSBASINSI 1" in content) or ("HMSMETSI 1" in content)
    if not si_on:
        print("Project is not in SI/metric mode (HMSBASINSI/HMSMETSI both 0 "
              "or absent) -- this fix only applies after a metric switch. "
              "No changes made.")
        return

    field_re = re.compile(r"^(HECROUTEKINL |RCRLNTH )([\d.]+)")
    changes = []
    for idx, line in enumerate(lines):
        m = field_re.match(line.strip())
        if not m:
            continue
        old_val = float(m.group(2))
        if old_val == 0.0:
            continue  # placeholder/unused reach, leave as-is
        new_val = old_val / FT_PER_M
        line_ending = "\r\n" if line.endswith("\r\n") else "\n"
        new_line = f"{m.group(1)}{new_val:.8f}{line_ending}"
        changes.append((idx, m.group(1).strip(), old_val, new_val, new_line))

    print(f"\n{'DRY RUN' if not args.commit else 'COMMIT'}: "
          f"{len(changes)} reach length field(s) to convert\n")
    print(f"{'Field':<16}{'Old (raw)':>14}{'New (true m)':>14}")
    for idx, field, old_val, new_val, _ in changes:
        print(f"{field:<16}{old_val:>14.5f}{new_val:>14.5f}")

    if not args.commit:
        print("\nDry run only -- no file written. Re-run with --commit to write changes.")
        return

    backup_path = args.tre_path + ".backup_reachlength"
    shutil.copy2(args.tre_path, backup_path)
    print(f"\nBackup written to {backup_path}")

    for idx, field, old_val, new_val, new_line in changes:
        lines[idx] = new_line

    with open(args.tre_path, "w", encoding="utf-8", newline="") as f:
        f.writelines(lines)

    print(f"Converted {len(changes)} reach length field(s) to true meters in {args.tre_path}")


if __name__ == "__main__":
    main()
