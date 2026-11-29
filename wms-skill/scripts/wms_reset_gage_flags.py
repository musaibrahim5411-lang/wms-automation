#!/usr/bin/env python3
"""
wms_reset_gage_flags.py

Fixes a confirmed WMS side effect: opening a basin's HMS Properties
dialog (e.g. to set Loss Method / Transform Method) resets that
basin's HECPTGAGEWEIGHTS / HECPRGAGEWEIGHTS resolution flag from 2
(resolved/computed) to 0 (unresolved), even though the weight VALUES
themselves are untouched and stay correct.

This script scans every basin's weight block in the .tre, and for any
basin whose flags are 0 (or otherwise not all 2), rewrites just the
leading flag digit on each weight line back to 2 -- leaving the
weight/gage values completely unchanged.

Usage:
    python3 wms_reset_gage_flags.py <tre_path>              # dry-run report only
    python3 wms_reset_gage_flags.py <tre_path> --commit      # write changes

Safe to run any time after the user sends back a WMS-saved .tre -- it is
a no-op (0 basins to fix) if nothing needs resetting.
"""
import argparse
import re
import shutil
import sys


# Matches one basin's block: BASIN <name> ... HECPTGAGEWEIGHTS <n> ... lines ...
# (optionally followed by a HECPRGAGEWEIGHTS block, which uses the same flag convention)
WEIGHT_BLOCK_RE = re.compile(
    r"(BASIN (?P<name>\S+)\r?\n"
    r"(?:(?!BASIN ).)*?"
    r"(?P<label>HECPTGAGEWEIGHTS|HECPRGAGEWEIGHTS) (?P<count>\d+)\r?\n"
    r"(?P<entries>(?:\d+ [\d.]+ \S+\r?\n)*))",
    re.DOTALL,
)

ENTRY_RE = re.compile(r"^(\d+)( [\d.]+ \S+)$")


def find_basin_weight_blocks(content):
    """Return list of (basin_name, label, full_match_span, entries_text) for every
    HECPTGAGEWEIGHTS/HECPRGAGEWEIGHTS block found."""
    results = []
    for m in WEIGHT_BLOCK_RE.finditer(content):
        results.append(m)
    return results


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("tre_path")
    ap.add_argument("--commit", action="store_true")
    args = ap.parse_args()

    with open(args.tre_path, encoding="utf-8", errors="replace") as f:
        content = f.read()

    matches = find_basin_weight_blocks(content)
    if not matches:
        print("No HECPTGAGEWEIGHTS/HECPRGAGEWEIGHTS blocks found -- nothing to check.")
        return

    # Track basins needing a fix, and build the replacement content.
    to_fix = []
    new_content = content
    offset = 0

    for m in matches:
        name = m.group("name")
        label = m.group("label")
        entries_text = m.group("entries")
        lines = [l for l in entries_text.splitlines() if l.strip()]
        flags = [l.strip().split()[0] for l in lines]

        if all(f == "2" for f in flags):
            continue  # already resolved, nothing to do

        to_fix.append((name, label, flags))

        # Rebuild entries with flag forced to 2, preserve rest of each line exactly
        new_lines = []
        for line in entries_text.splitlines(keepends=True):
            stripped = line.rstrip("\r\n")
            eol = line[len(stripped):]
            if not stripped.strip():
                new_lines.append(line)
                continue
            em = ENTRY_RE.match(stripped.strip())
            if not em:
                new_lines.append(line)
                continue
            new_line = "2" + em.group(2)
            new_lines.append(new_line + eol)
        new_entries_text = "".join(new_lines)

        start, end = m.start("entries"), m.end("entries")
        new_content = (
            new_content[: start + offset]
            + new_entries_text
            + new_content[end + offset :]
        )
        offset += len(new_entries_text) - len(entries_text)

    if not to_fix:
        print(f"Checked {len(matches)} weight block(s) across all basins -- all flags already 2 (resolved). Nothing to fix.")
        return

    print(f"Basins needing flag reset ({len(to_fix)}):")
    for name, label, flags in to_fix:
        print(f"  {name} [{label}]: flags {flags} -> all reset to 2")

    if not args.commit:
        print("\nDry run only -- no file written. Re-run with --commit to write changes.")
        return

    backup_path = args.tre_path + ".backup_gageflags"
    shutil.copy2(args.tre_path, backup_path)
    print(f"\nBackup written to {backup_path}")

    with open(args.tre_path, "w", encoding="utf-8", newline="") as f:
        f.write(new_content)
    print(f"Wrote flag reset for {len(to_fix)} basin(s) to {args.tre_path}")


if __name__ == "__main__":
    sys.exit(main())
