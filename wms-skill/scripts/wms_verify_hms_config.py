#!/usr/bin/env python3
"""Verify a .tre matches the confirmed-working HEC-HMS configuration:
model type and Routing method. Read-only -- never modifies the
network or attempts to switch a project INTO this state (that switch
itself needs to happen in WMS's own GUI, too many interdependent
dialogs to safely automate blind).

NOTE: does NOT check HMSSCSLOSS/HMSSCSTRANS presence -- confirmed
these bare flags are standard per-basin template storage present
regardless of active model type (found present on a genuinely-HEC-1
.tre, before any HMS switch). Only model type + routing flags are
reliable discriminators.

Usage:
    python3 wms_verify_hms_config.py <project.tre>
"""
import re
import sys


def main():
    if len(sys.argv) != 2:
        print("Usage: python3 wms_verify_hms_config.py <project.tre>")
        sys.exit(1)

    tre_path = sys.argv[1]
    with open(tre_path, encoding="utf-8", errors="replace") as f:
        content = f.read()

    checks = []

    is_hms = "MT_HECHMSTREEMODEL" in content
    has_tr55 = "INITIALIZETR55" in content
    checks.append(("Model type = HEC-HMS", is_hms and has_tr55,
                    f"MT_HECHMSTREEMODEL={'present' if is_hms else 'MISSING'}, "
                    f"INITIALIZETR55={'present' if has_tr55 else 'MISSING'}"))

    reach_method = "HMSREACHMETHOD 1" in content
    musk_count = len(re.findall(r"^HECMUSKINGUMCUNGEROUTE\s*$", content, re.MULTILINE))
    checks.append(("Routing = Muskingum-Cunge Std.",
                    reach_method and musk_count > 0,
                    f"HMSREACHMETHOD 1={'present' if reach_method else 'MISSING'}, "
                    f"{musk_count} reach(es) with HECMUSKINGUMCUNGEROUTE"))

    print("(Not checking Loss/Transform flags -- HMSSCSLOSS/HMSSCSTRANS are "
          "confirmed present regardless of active model type, so their "
          "presence alone doesn't verify anything. Model type + routing are "
          "the only reliable indicators found so far.)\n")

    all_ok = True
    for name, ok, detail in checks:
        status = "OK" if ok else "MISMATCH"
        if not ok:
            all_ok = False
        print(f"[{status}] {name}\n         {detail}")

    print()
    if all_ok:
        print("All checks passed -- project matches the confirmed HEC-HMS configuration.")
    else:
        print("One or more checks failed. This script does NOT fix or switch model "
              "type/methods -- that needs to happen in WMS's own GUI. Use this output "
              "to see exactly what's missing before asking the user to make the switch.")


if __name__ == "__main__":
    main()
