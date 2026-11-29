#!/usr/bin/env python3
"""Switch a WMS project's .tre to HEC-HMS model type + SI/Metric units,
headlessly -- no WMS GUI round-trip needed.

Confirmed (2026-08-24) on the reference reference project
by doing the switch live in WMS (Modules toolbar -> Hydrologic
Modeling Module -> HMS Job Control dialog -> Basin Options tab +
Meteorological Options tab -> SI/Metric), saving, then diffing the
saved .tre against the pre-switch original field by field. The switch
is exactly 3 mechanical text replacements -- nothing else in the file
changes:

    MT_HEC1TREEMODEL  -> MT_HECHMSTREEMODEL
    HMSBASINSI 0      -> HMSBASINSI 1
    HMSMETSI 0        -> HMSMETSI 1

Confirmed NOT touched by the switch (checked directly): BASINAREA,
BASINMAXFLOWDISTANCE, BASINMAXFLOWSLOPE stay byte-for-byte identical --
WMS stores these in project-native units (meters/km^2 for a UTM
project) regardless of the display-unit toggle.

This script does NOT set INITIALIZETR55 -- confirmed (second test,
same project) that flag is not reliably added by this switch alone;
don't rely on its presence/absence as a signal either way.

Does NOT touch reach lengths (HECROUTEKINL/RCRLNTH) -- run
wms_fix_reach_length_units.py --commit immediately after this script,
same as after a GUI-driven switch (the Stage 2b bug still applies).

Does NOT set per-basin Loss/Transform method or Reach routing method
-- those are separate GUI dropdown selections, not confirmed as simple
flag flips. Still do those in WMS's own GUI.

Usage:
    python3 wms_switch_hms_metric.py <project.tre> --commit
    python3 wms_switch_hms_metric.py <project.tre> --model-type-only --commit

**Default behavior (no --model-type-only) is now the standard step to
run on every new/uploaded project** (per the user, 2026-08-24, updated
from an earlier version that only defaulted model type) -- switch
BOTH model type to HEC-HMS AND units to SI/Metric automatically,
don't wait to be asked, don't leave a project at WMS's own default of
HEC-1/English. Follow immediately with
`wms_fix_reach_length_units.py --commit` (Stage 2b bug always follows
a metric switch).

--model-type-only: apply ONLY the MT_HEC1TREEMODEL -> MT_HECHMSTREEMODEL
replacement, skip the two unit-system replacements. Use this only if
The user explicitly asks to keep a project in English units while still
switching to HMS -- not the default path anymore.
"""
import re
import sys
import shutil
import argparse


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("tre_path")
    ap.add_argument("--model-type-only", action="store_true",
                     help="Only switch MT_HEC1TREEMODEL -> "
                          "MT_HECHMSTREEMODEL, skip unit-system fields. "
                          "This is the default step for every new project.")
    ap.add_argument("--commit", action="store_true",
                     help="Actually write changes. Default is dry-run.")
    args = ap.parse_args()

    with open(args.tre_path, encoding="utf-8", errors="replace") as f:
        content = f.read()

    changes = []

    if "MT_HEC1TREEMODEL" in content:
        changes.append(("MT_HEC1TREEMODEL", "MT_HECHMSTREEMODEL",
                         content.count("MT_HEC1TREEMODEL")))
    elif "MT_HECHMSTREEMODEL" in content:
        print("NOTE: MT_HECHMSTREEMODEL already present -- model type "
              "already HMS, skipping that replacement.")
    else:
        print("WARNING: neither MT_HEC1TREEMODEL nor MT_HECHMSTREEMODEL "
              "found -- unexpected .tre structure, check manually before "
              "trusting this script on this project.")

    if not args.model_type_only:
        if "HMSBASINSI 0" in content:
            changes.append(("HMSBASINSI 0", "HMSBASINSI 1",
                             content.count("HMSBASINSI 0")))
        elif "HMSBASINSI 1" in content:
            print("NOTE: HMSBASINSI already 1 -- skipping that replacement.")

        if "HMSMETSI 0" in content:
            changes.append(("HMSMETSI 0", "HMSMETSI 1",
                             content.count("HMSMETSI 0")))
        elif "HMSMETSI 1" in content:
            print("NOTE: HMSMETSI already 1 -- skipping that replacement.")

    if not changes:
        print("\nNo changes to make -- project already in HMS+SI mode "
              "(or .tre structure not recognized, see warnings above).")
        return

    print(f"\n{'DRY RUN' if not args.commit else 'COMMIT'}: "
          f"{len(changes)} replacement(s) to make\n")
    for old, new, count in changes:
        print(f"  {old!r} -> {new!r}  ({count} occurrence(s))")

    if not args.model_type_only:
        print("\nReminder: run wms_fix_reach_length_units.py --commit "
              "immediately after this, to fix the known reach-length bug.")

    if not args.commit:
        print("\nDry run only -- no file written. Re-run with --commit "
              "to write changes.")
        return

    backup_path = args.tre_path + ".backup_hms_metric_switch"
    shutil.copy2(args.tre_path, backup_path)
    print(f"\nBackup written to {backup_path}")

    new_content = content
    for old, new, _ in changes:
        new_content = new_content.replace(old, new)

    with open(args.tre_path, "w", encoding="utf-8", newline="") as f:
        f.write(new_content)

    print(f"Wrote {len(changes)} replacement(s) to {args.tre_path}")


if __name__ == "__main__":
    main()
