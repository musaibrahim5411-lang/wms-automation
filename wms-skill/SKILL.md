---
name: wms
description: "Headless automation for Aquaveo WMS (Watershed Modeling System) project files -- creating/fixing rain gage coverages, writing SCS Curve Number, computing SCS Lag Time / TC data, and computing basin-to-raingage weights (Thiessen/area-weighted), all by directly editing the .tre/.map/.wms project files instead of clicking through the GUI. Also covers wms-bridge, a live pywinauto MCP tool for the steps that need the GUI. Use this whenever the user mentions WMS, .tre/.map/.wms files, rain gages, curve number (CN), TCDATA, SCS lag time, or basin gage weighting in the context of hydrologic/watershed modeling -- even if they don't explicitly ask to \"automate\" anything, since editing these files by hand is highly error-prone."
---

# WMS headless automation

Aquaveo WMS project files (`.tre`, `.map`, `.wms`) are undocumented,
version-sensitive formats. This skill lets you edit them directly
(no GUI needed) for CN, TCDATA/Lag Time, and rain gage coverage
creation. **Basin-to-gage WEIGHTING is the one exception** -- see
the dedicated section below before doing that headlessly.

For any part of the format not already covered here, get a real
WMS-authored before/after pair first (see the last section).

## wms-bridge (live WMS GUI automation)

The user has a working MCP server, `wms-bridge` (its source is not
included in this repository yet), registered in his Claude Desktop
config alongside icm-bridge/hechms-bridge/hy8-bridge/arcgis-bridge.
It exposes:
- `wms_list_windows()` -- lists visible windows/dialogs, e.g. to find
  an open "HEC Gage Weights" or "Rain Gage Properties" dialog's hwnd.
- `wms_run_pywinauto(python_code)` -- runs arbitrary Python with
  `pywinauto`, `win32gui`, `Application`, and `find_wms_window()`
  already in scope. It can also just read/write plain files on disk
  (e.g. `open(tre_path)`), not only do UI automation -- useful for
  verifying a `.tre` after the user saves in WMS, without asking them
  to re-upload.

WMS's rain-gage-weighting grid (`MFCGridCtrl` class) does NOT expose
cells via UI Automation or standard Win32 messages -- it's an
owner-drawn control. Clicking a specific cell requires either finding
an actual child HWND (works for real buttons/combos, e.g. the
"Coverage:" combo in "Rain Gage Properties" -- auto_id "1020", plain
ComboBox, `.select("Rain Gage")` works fine) or pixel-coordinate
clicking derived from a live screenshot (`win.capture_as_image()` +
PIL analysis of gridline colors) for the grid itself -- ask the user
to open the relevant dialog first, don't guess coordinates blind.

**Always ask the user to save (File -> Save / Ctrl+S) in WMS before
switching to another module, dialog, or workflow step -- and before
you read the `.tre`/`.map`/`.wms` off disk to inspect or diff.**
Confirmed directly on the reference project: after making a change live
(e.g. the Hydrologic Modeling Module's HMS Job Control dialog), the
on-disk file did NOT reflect it until an explicit save -- `os.stat`
showed the old mtime/size even though the live session visually
showed the change. Reading the file too early silently shows stale
data with no error, so this isn't optional politeness -- verify via
mtime (see the "Editing files directly on disk" section below) before
trusting anything read off disk, and prompt for a save whenever the
user is about to move to a different module or dialog.

### Editing files directly on disk via wms-bridge -- ask for the path first

`wms_run_pywinauto` runs arbitrary Python on the user's machine, not just
UI automation -- it can `open()`/read/write any file by path, run any
of this skill's `scripts/*.py` against it, etc. When wms-bridge is
available, prefer this over asking the user to upload/download files:
no upload needed to read or inspect a project, and no download+
reupload round-trip needed to write a change -- edit the `.tre`/
`.map`/`.wms` on disk directly, in place, at the path he gives.

**Always ask the user for the exact file path(s) first**, before running
any read or edit through wms-bridge -- don't assume a path from
earlier in the conversation still applies, and don't guess a path
from a partial one he mentions in passing. Once he gives a path,
proceed the same as the upload-based workflow otherwise: dry-run /
preview first, confirm, then commit -- the only thing that changes is
*how* the file is read/written (`wms_run_pywinauto` code touching the
path directly, e.g. `open(path)` or shelling out to a
`scripts/*.py`), not the confirm-before-commit discipline.

## Never assume project-specific details carry over

Every script takes file paths and key parameters as arguments --
nothing is hardcoded to a specific project. Basin/gage matching is
done structurally (`BASIN <name>` lines), never by pattern-matching
name text, so any naming convention works. Always re-confirm per
project, never reuse a previous project's values:

- **File paths/names** -- ask each time.
- **UTM zone / EPSG code** -- `wms_create_raingage_coverage.py` and
  `wms_thiessen_gage_weights.py` both take a UTM EPSG argument. Ask,
  or check the project's own coordinate system rather than assuming
  (e.g. first-region projects used EPSG:32637 / UTM 37N; a second test-area
  project used EPSG:32638 / UTM 38N -- these are NOT interchangeable,
  confirm from basin XY coordinates + rough lat/lon before running).
- **Rainfall shapefile depth field** -- defaults assumed
  `RP_100DDCC` previously; always ask/confirm per project, don't
  assume it carries over.

## Step through this one stage at a time

**Fixed order, gather files upfront in this sequence -- don't wait
until Stage 3 to ask for the shapefile.** Ask in plain chat messages
(there's no separate "upload" tool/widget to trigger -- just ask
clearly and wait for the attachment; `ask_user_input_v0` is for
picking between a few options, not for file uploads).

1. **Ask for the rainfall shapefile first** (`.shp` + its `.shx`/
   `.dbf`/`.prj`/`.cpg` siblings), even before the project files --
   Stage 3 needs it and there's no reason to block on it later.
   Inspect it immediately once uploaded: list its fields (don't
   assume `RP_100DDCC` -- confirm), and note the coordinate range so
   the UTM zone can be cross-checked once basin coordinates are
   available.
2. **Then ask for the project files**: `.tre` (always), `.map` and
   `.wms` (needed for coverage/gage work).
3. Confirm UTM EPSG from the basin XY coordinates (never assume it
   carries over from a past project).
4. **Default model type to HEC-HMS AND SI/Metric units, automatically,
   on every new/uploaded project -- don't wait to be asked, don't leave
   it at WMS's own default of HEC-1/English.** Run
   `wms_switch_hms_metric.py <project.tre> --commit` (no
   `--model-type-only` flag -- apply all 3 replacements) early, right
   after gathering the project files, then immediately run
   `wms_fix_reach_length_units.py <project.tre> --commit` (Stage 2b
   bug always follows a metric switch). Standing instruction from the user
   (2026-08-24, updated from an earlier version of this note that only
   defaulted model type) -- same category as the Stage 2b reach-length
   auto-fix -- narrow, confirmed-safe, no dry-run discussion needed for
   these fields. If the user ever wants to KEEP a project in HEC-1/English
   units for some reason, he'll say so explicitly -- the default is now
   always HMS+SI unless told otherwise.
4b. **Remind the user to set Loss Method = SCS Curve Number and Transform
   Method = SCS Unit Hydrograph (SCS Lag) per basin, in WMS's own GUI
   (HMS Properties dialog, per basin).** This is a required manual
   step, not headless -- confirmed (2026-08-24, see Stage 2's HMS
   Loss/Transform notes) that this selection leaves NO detectable
   trace in `.tre`/`.map`/`.wms`: `HMSSCSLOSS`/`HMSSCSTRANS` bare
   flags are present in every basin's modeling block regardless of
   whether the selection was ever made (confirmed present even on a
   genuinely-HEC-1, pre-switch `.tre`), so their presence can't be
   used as a signal and there's nothing to write headlessly. Surface
   this as an explicit checklist item whenever the model type gets
   switched to HMS (Stage 4/step above) -- don't let it get missed
   just because it produces no visible diff to check against.
5. Run Stage 1 (CN) -> Stage 2 (TCDATA + Lag, with the L-unit and
   Y-source corrections from Stage 2's notes applied by default, not
   as an afterthought) -> Stage 2b (reach-length metric-conversion
   check, run automatically whenever the project uses/switches to
   metric units -- don't wait for the user to notice stale reach
   lengths) -> Stage 3 (rain gage coverage, using the shapefile
   already gathered in step 1) -> Stage 4 (gage weights).

Confirm each stage's dry-run with the user before `--commit`, same
discipline as always -- "fixed order" means don't skip gathering
inputs late, not skip the dry-run/confirm/commit loop.

### Stage 0 -- get the project files

Ask for `.tre` (always), `.map` and `.wms` (needed for
coverage/gage work). Work on copies; every script also writes its own
`.backup*` file before committing.

### Stage 1 -- Curve Number (CN)

Two ways to get CN values -- **ask which one applies** (there's no
upload/file-picker widget, just ask in chat and wait for the
answer/path):

**Option A -- The user supplies the values directly.** Ask for CN values
(a CSV/text `basin_name,CN` per line, or values pasted in chat which
you write to a temp file yourself). Skip straight to the write step
below.

**Option B -- compute CN via ArcGIS Pro Zonal Statistics, from a CN
raster + catchments polygon layer already in an ArcGIS Pro project.**
Ask the user to drop the CN raster and catchments layer into an ArcGIS
Pro project, close ArcGIS Pro (frees the project for the headless
bridge), and give you the `.aprx` path. Then, via `arcgis-bridge`
(`arcgis_run_python`, headless subprocess -- ArcGIS Pro must be
closed):

1. Open the `.aprx`, list layers, confirm with the user which is the CN
   raster and which is the catchments polygon layer if not obvious.
2. Find the catchments layer's basin-name field (confirmed pattern:
   a field like `BASINNAME` holding values matching the `.tre`'s
   `BASIN <n>` names directly -- verify per project, don't assume the
   field name).
3. **Check CRS match between the raster and the catchments layer
   before running anything** -- `arcpy.Describe(...).spatialReference`
   on both. A mismatch is common (e.g. catchments in UTM 38N, a
   raster named for a different region in UTM 37N) -- verify real
   spatial overlap by projecting the catchments extent corners into
   the raster's CRS and confirming they fall inside its extent,
   rather than trusting the raster's filename/region label.
4. **If the raster is large (check `arcpy.Raster(path).width/height`
   -- a national-scale raster can be billions of pixels), clip it to
   the catchments extent (+ a couple km buffer) in the raster's OWN
   native CRS first**, before any reprojection -- reprojecting a huge
   raster on the fly is slow/crash-prone. Then `ProjectRaster` the
   small clip into the catchments' CRS (nearest-neighbor resampling
   is fine for a categorical/CN-like raster).
5. Run `arcpy.sa.ZonalStatisticsAsTable` (zone=catchments,
   zone_field=basin-name field, value_raster=the clipped+reprojected
   raster, statistic=MEAN) inside a `try`/`except` -- **do not assume
   Spatial Analyst works**, see the fallback below.
6. Read the output table (`BASINNAME`, `MEAN`) into a
   `basin_name -> CN` dict and confirm the values with the user before
   writing (share the mean/count/min/max table, flag any basin with
   very low pixel count as possibly unreliable).

**Known failure mode -- Spatial Analyst license corruption.**
`ZonalStatisticsAsTable` (and even a bare
`arcpy.CheckOutExtension("Spatial")`) can crash the headless worker
process outright, unrelated to the data -- confirmed cause on the user's
machine: ArcGIS Pro's "invalid certificate detected / corrupt
installation" bug (one of ArcGIS Pro's own installed library DLLs no
longer matches Esri's signed hash, usually from a third-party
install, antivirus rewrite, or a `pip install` run directly into the
default `arcgispro-py3` environment instead of a cloned copy). Esri's
fix is Repair or clean reinstall of ArcGIS Pro -- but if that isn't
possible right away, **use this numpy workaround instead, which only
needs core arcpy (Conversion + Data Management), never
`arcpy.sa`/the Spatial Analyst extension**:

1. `arcpy.management.AddField` an integer `ZONEID` on the catchments
   layer, populate it from `OID@` via `UpdateCursor` (PolygonToRaster
   needs a numeric value field; the basin-name field is text).
2. Set `arcpy.env.snapRaster`/`extent`/`cellSize` to match the CN
   raster exactly, then `arcpy.conversion.PolygonToRaster` (Conversion
   toolbox, no SA license needed) to rasterize the catchments into a
   zone-ID grid at the SAME cell size/extent/CRS as the CN raster --
   confirm both rasters end up with identical `.width`/`.height`/
   `.extent` before proceeding.
3. `arcpy.RasterToNumPyArray` (core arcpy, no SA needed) on both the
   zone raster and the CN raster -> two aligned numpy arrays.
4. Per unique zone ID (excluding nodata): mask both arrays, take the
   plain mean of the CN pixels in that zone, map zone ID back to
   basin name via the catchments attribute table.

Confirmed on the reference project: this workaround's results matched
The user's separately-supplied manual CN values almost exactly (all
within ~0.04 CN) -- validates both the workaround and the earlier
manually-supplied values in one pass. Small residual differences vs.
a native zonal-stats run are expected from resampling/cell-assignment
choices (`CELL_CENTER` vs. area-weighted at boundary pixels) --
immaterial for CN at this precision.

Either way, once you have a `basin_name -> CN` dict (from the user
directly, native Zonal Statistics, or the numpy workaround), write a
`cn_values.txt` and proceed:

```
python3 scripts/wms_write_cn_tre.py <project.tre> cn_values.txt --dry-run
python3 scripts/wms_write_cn_tre.py <project.tre> cn_values.txt
```
(cn_values.txt: tab/space-separated `basin_name  CN` per line.)

### Stage 2 -- TCDATA + SCS Lag Time

Requires Stage 1 done first. Two TCDATA sourcing variants exist --
**check which the project needs before running either**:

- `wms_write_tcdata_from_tre.py` -- sources L, Y, CN directly from the
  `.tre`/`.map` (no `.wms` HDF5 Slopes lookup). Use this when the
  `.wms` HDF5 has NO `Hydrologic Tree Data/SWMM Drain Data/Slopes`
  group (check first -- common on projects without a SWMM Drain Data
  coverage).

  **Verified against a real WMS "Basin Time Computation" dialog**
  (Project Explorer -> right-click basin -> Compute Lag Time) on the
  reference reference project, basin 16B: dialog showed
  L=36204.794 ft, CN=80.998, Y=6.478%, Lag=2.14 hrs. An earlier version
  of this script got Lag=2.27 hrs -- WRONG -- from two bugs, both now
  fixed in the current script:

  1. **L must be converted to feet.** `BASINMAXFLOWDISTANCE` in the
     `.tre` is stored in the project's native length units (meters,
     for a UTM project) -- the SCS Lag formula is imperial.
     `L_ft = L_m * 3.28084`. Exact match confirmed: 11035.22136 m *
     3.28084 = 36204.796 ft vs dialog's 36204.794 ft.
  2. **Y must NOT come from `BASINMAXFLOWSLOPE`** in the `.tre`
     modeling section (an earlier version of this skill said to use
     it "as-is" -- that was wrong, or at least doesn't generalize to
     this project). `BASINMAXFLOWSLOPE` is a different (simple
     end-to-end) slope definition. The real Y WMS uses matches
     **field index 9 (0-based) of the `.map` file's
     `POLYGONBASIN <name> ...` line** (10th whitespace-separated
     token after the basin name). Confirmed exact match for basin 16B
     (0.06477674 -> 6.477674%, dialog shows 6.478%). This value
     varies basin-to-basin independently of `BASINMAXFLOWSLOPE` (not
     a fixed ratio between them) -- likely a 10-85 or similarly
     weighted slope computed during delineation, distinct from the
     simple end-to-end `BASINMAXFLOWSLOPE`.

  **Only verified against ONE basin's dialog (16B).** Before fully
  trusting this on a new project, verify at least one more basin's WMS
  dialog values against the script's dry-run output.

  **Re-applying the fix after WMS has touched the file:** confirmed
  safe on a real case -- The user opened the corrected project in WMS,
  switched model type from HEC-1 to HEC-HMS (`MT_HEC1TREEMODEL` ->
  `MT_HECHMSTREEMODEL`, `INITIALIZETR55` added), and manually set
  Loss Method = SCS Curve Number and Transform = SCS Unit Hydrograph
  per sub-basin. When he re-uploaded that file, TCDATA `L` had
  reverted to raw meters for 2 of 15 basins (WMS's own "Basin
  Variables" recompute apparently writes L back in project-native
  units for whichever basins it touches) while the other 13 kept our
  ft-converted value and all 15 `HECSCSTLAG` values were still
  correct. Re-running `wms_write_tcdata_from_tre.py` +
  `wms_write_lag_tcdata.py --commit` against the re-uploaded file
  fixed the 2 reverted basins and reproduced identical Lag values
  (to 6 decimal places) for the other 13 -- confirms the script is
  idempotent and safe to re-run any time you suspect WMS may have
  touched TCDATA. It only touches `TCDATA`/`TCDATAVAR`/`HECSCSTLAG`
  lines -- HMS-specific additions (`HMSSCSLOSS`, `HMSSCSTRANS` flags,
  routing blocks, `delmarva`/`PRF_100` XYS unit-hydrograph curves) are
  untouched.

  **HMS Loss/Transform mechanics -- CORRECTED (2026-08-24):** the
  earlier claim below ("selecting Loss=SCS CN and Transform=SCS UH...
  writes bare flag markers") is WRONG -- retracted after an
  exhaustive before/after diff (real user-fixed project vs. our
  pre-fix version, byte-level across `.tre` every basin block, `.map`,
  and `.wms` HDF5 every dataset). `HMSSCSLOSS`/`HMSSCSTRANS` are
  present identically in BOTH versions -- confirmed these flags do
  NOT record whether the user ever made the Loss/Transform selection;
  they're inert per-basin template storage regardless. **Setting Loss
  Method = SCS Curve Number and Transform Method = SCS Unit Hydrograph
  per basin is a required, GUI-only, per-basin step with no headless
  equivalent** -- it leaves no trace anywhere in the project files to
  write, verify, or reconstruct. Don't attempt this headlessly; always
  do it in WMS's own HMS Properties dialog, per basin, and don't treat
  `HMSSCSLOSS`/`HMSSCSTRANS` presence as evidence it was done.

  What IS confirmed and safe headlessly: HMS reads the SAME
  `HECLOSS1CRVNBR_LS` (CN) and `HECSCSTLAG` (Lag) fields already
  written by `wms_write_cn_tre.py` / `wms_write_lag_tcdata.py`, so
  writing those once (Stage 1 + Stage 2) is sufficient for both HEC-1
  and HEC-HMS output -- no separate HMS-mode CN/Lag write step needed.
  Don't confuse `HMSLAGL`/`HMSLAGTIME` with the basin transform lag --
  those sit inside `ENDROUTINGDATA` blocks and are REACH ROUTING lag
  parameters (Muskingum/lag routing method), unrelated to the SCS
  Transform's basin lag time.

  **HMS Reach routing method, confirmed:** `HMSREACHMETHOD 1` (global,
  in the `HMSGENERALBEGIN` block) and the per-reach bare flag
  `HECMUSKINGUMCUNGEROUTE` together correspond to WMS's "HMS
  Properties" (Type: Reaches) dialog showing Routing Method =
  **Muskingum Cunge Std.** (NOT the "Muskingum Cunge 8-Point"
  variant) -- confirmed by screenshot on the reference project, all
  reaches shown with Routing Method = "Muskingum Cunge", Cross
  Section Shape = Trapezoid. Same pattern as Loss/Transform: presence
  of the per-reach flag = active method, other methods' parameter
  blocks (`HECROUTEKIN...` for Kinematic Wave, `HECROUTEMUSK...` for
  plain Muskingum, `HECROUTESTRAD...` for Straddle-Stagger) exist as
  unused storage regardless of which is active.

  **Confirmed target HMS configuration -- check a `.tre` against this
  checklist whenever verifying HMS setup, rather than re-deriving it
  each time:**
  - Model type = HEC-HMS: `MT_HECHMSTREEMODEL` present (not
    `MT_HEC1TREEMODEL`). This is the ONE reliable model-type
    discriminator. **Correction (2026-08-24):** `INITIALIZETR55` is
    NOT reliably added alongside it -- a second, independent test on
    the same reference project (switch model type + Basin/Met units to SI
    only, via the Modules toolbar -> Hydrologic Modeling Module ->
    HMS Job Control dialog, WITHOUT touching per-basin Loss/Transform
    dropdowns) produced `MT_HECHMSTREEMODEL` with NO `INITIALIZETR55`
    anywhere in the file. The earlier note assumed the two always
    travel together; they don't -- `INITIALIZETR55` may depend on
    which HMS-mode dialogs were actually touched (e.g. per-basin
    Loss/Transform selection), not on the model-type switch alone.
    Check `MT_HECHMSTREEMODEL` only; don't treat `INITIALIZETR55`'s
    absence as evidence the switch didn't happen.
  - Routing = Muskingum-Cunge Std.: `HMSREACHMETHOD 1` in
    `HMSGENERALBEGIN`, plus the per-reach bare flag
    `HECMUSKINGUMCUNGEROUTE` on every reach that actually routes flow
    (zero-length placeholder reaches, see Stage 2b, won't have real
    routing regardless of the flag). Also reliable -- confirmed
    `HECMUSKINGUMCUNGEROUTE` count is 0 on a genuinely-HEC-1 `.tre`
    and matches the reach count on a genuinely-HEC-HMS one.
  - **Loss/Transform flags are NOT a reliable discriminator --
    correction, found by testing the verifier script itself:**
    `HMSSCSLOSS`/`HMSSCSTRANS` bare flags are present for all 15
    basins even in the ORIGINAL, genuinely-HEC-1
    (`MT_HEC1TREEMODEL`) reference `.tre`, before any HMS switch ever
    happened. These flags are standard per-basin template storage
    written regardless of active model type -- same "unused storage"
    pattern the Reach routing note above already describes for other
    routing methods, just not previously recognized as applying to
    Loss/Transform too. Their presence alone proves nothing about
    whether SCS CN/UH is actually the active method; only the model
    type flag (`MT_HECHMSTREEMODEL`) determines whether they're read
    at all. Don't check for them when verifying HMS configuration --
    check model type + routing only.
  This is the confirmed-working configuration from the reference project
  (the user set this up manually in WMS's own GUI, per the "Re-applying
  the fix" note above) -- treat it as the known-good target.

  **Update (2026-08-24): the model-type + Basin/Met-units switch
  ITSELF is now safe to replicate headlessly** -- narrower than the
  earlier blanket caution below suggests. Confirmed by doing the
  switch live via wms-bridge on the reference project (Modules toolbar ->
  Hydrologic Modeling Module -> HMS Job Control dialog -> Basin
  Options tab + Meteorological Options tab -> SI/Metric), saving, then
  diffing the saved `.tre` against the pre-switch original field by
  field. The switch is exactly these 3 mechanical text replacements,
  nothing else:
  1. `MT_HEC1TREEMODEL` -> `MT_HECHMSTREEMODEL` (single occurrence)
  2. `HMSBASINSI 0` -> `HMSBASINSI 1`
  3. `HMSMETSI 0` -> `HMSMETSI 1`

  Confirmed NOT touched by the switch (checked directly, not
  assumed): `BASINAREA`, `BASINMAXFLOWDISTANCE`, `BASINMAXFLOWSLOPE`
  stay byte-for-byte identical -- WMS stores these in project-native
  units (meters/km² for a UTM project) regardless of the display-unit
  toggle, so no rescaling is needed for them. The ONE thing that does
  need a headless follow-up is the already-known reach-length bug
  (Stage 2b) -- run `wms_fix_reach_length_units.py --commit`
  immediately after, same as after a GUI-driven switch.

  `scripts/wms_switch_hms_metric.py` implements the 3 replacements
  above (dry-run by default, idempotent -- safe to re-run, skips any
  replacement already applied):
  ```
  python3 scripts/wms_switch_hms_metric.py <project.tre>
  python3 scripts/wms_switch_hms_metric.py <project.tre> --commit
  python3 scripts/wms_fix_reach_length_units.py <project.tre> --commit
  ```
  No GUI round-trip required for model-type + units. Still keep the
  broader caution below in mind for anything beyond that (e.g. actually
  setting per-basin Loss/Transform methods, or Reach routing method --
  those involve dropdown selections per element and are NOT confirmed
  as simple flag flips, so still do those in WMS's own GUI):

### Stage 2b -- Known WMS bug: reach lengths don't convert on unit switch

**Run this check automatically as part of Stage 2, every time --
don't wait for the user to notice or ask about it.** Reach lengths do
NOT auto-convert on a metric unit switch, and this is a genuine WMS
bug, not a misunderstanding. Confirmed on the reference project:

- The **Basin/Meteorologic Model Units toggle itself works
  correctly** -- switching to "SI (Metric)" in WMS's HMS Job Control
  dialog (Basin Options tab / Meteorological Options tab) correctly
  sets `HMSBASINSI 1` / `HMSMETSI 1` in the `.tre`'s
  `HMSGENERALBEGIN` block. Don't confuse this with the separate,
  `JOBUNITS`/`HECUNIT7` fields (CORRECTED 2026-11-27: `JOBUNITS` is the HEC-1 Job Control "Computation units" radio, Metric = 1, and the user sets it before switching to HMS -- see the "Still open" units note in "Headless rain-gage setup, end to end"; the rest of this sentence is the older reading) which
  stay at `0` regardless and are NOT what this dialog controls or
  what HMS reads -- their value is not a sign of anything broken.
- **BUT the "HMS Properties > Reaches" dialog's "Reach Length (m)"
  column relabels its unit suffix to "(m)" after the switch WITHOUT
  recalculating the underlying stored number.** `HECROUTEKINL` and
  `RCRLNTH` per reach keep whatever number was there when the
  project was last in English units -- confirmed directly: the user
  screenshotted the dialog post-switch, header said "(m)", value for
  reach 44C was `6556.13068` -- identical to the raw `.tre` value
  from before the switch.

**Fix:** for every non-zero `HECROUTEKINL` / `RCRLNTH`, divide by
`3.28084` (ft->m). Zero-length reaches (placeholder/unused reaches
with no real routing) are left as 0. Sanity-check the result against
the project's physical scale before committing -- a single reach
length anywhere near the size of the whole watershed's extent is a
red flag that it's still in feet.

**Standing instruction from the user: apply this fix directly, without
asking, whenever it's detected** -- i.e. whenever a `.tre` has
`HMSBASINSI 1` or `HMSMETSI 1` set AND has non-zero
`HECROUTEKINL`/`RCRLNTH` values that still look like feet (per the
physical-scale check above). This is the one exception to the
otherwise-universal "confirm each stage's dry-run before --commit"
discipline used everywhere else in this skill -- narrow in scope
(exactly this bug, exactly this fix), still backs up the file first
(`scripts/wms_fix_reach_length_units.py` writes `.backup_reachlength`
before writing, same as every other script here) and still prints a
before/after table so the user can see what changed after the fact. Every
OTHER stage/write in this skill still needs the normal dry-run/confirm/
commit sequence -- this standing instruction does not generalize
beyond this specific, well-confirmed bug.

```
python3 scripts/wms_fix_reach_length_units.py <project.tre> --commit
```
(No `--dry-run` step needed per the standing instruction above --
still refuses harmlessly and explains why if the project isn't
actually in SI mode.)

**Verification confidence is currently PARTIAL, not full.** An
independent geometric cross-check (shortest path through the `.map`
ARC/NODE network, which is unambiguously in true UTM meters per the
project WKT) was run against 5 reaches on the reference project:

| Reach | Network shortest-path (m) | Stored / 3.28084 (m) | Agreement |
|---|---|---|---|
| 37C | 5243.33 | 5369.68 | close, 2.4% |
| 34C | 2028.08 | 2086.63 | close, 2.9% |
| 32C | 3907.35 | 3650.88 | reasonable, 6.6% |
| 44C | 2254.77 | 1998.31 | reasonable, 11.4% |
| 31C | 355.30 | 754.49 | poor, 112% -- unreliable |

The divide-by-3.28084 direction is well supported (matches
physical-scale reasoning: raw values were often longer than the
whole basin cluster's diagonal extent, which is implausible for a
single connecting reach) but the exact converted number has NOT been
confirmed against a WMS-native recomputed ground truth the way basin
Lag Time was (via the Basin Time Computation dialog). The
network-shortest-path check is a rough proxy, not authoritative --
WMS's actual terrain-flow-path length algorithm can differ
meaningfully from a vector-arc shortest path, especially for short
reaches. **Before fully trusting a bulk conversion on a new project,
if WMS has any "recompute reach length from terrain" function,
run it for at least one reach and compare -- same pattern used to
nail down the SCS Lag Time fix via basin 16B's dialog.**

Then `wms_write_lag_tcdata.py` computes SCS Lag Time from the TCDATA
block and writes `HECSCSTLAG`. Dry-run first always.

```
python3 scripts/wms_write_tcdata_from_tre.py --tre After.tre --map After.map --dry-run
python3 scripts/wms_write_tcdata_from_tre.py --tre After.tre --map After.map --commit
python3 scripts/wms_write_lag_tcdata.py --tre After.tre --dry-run
python3 scripts/wms_write_lag_tcdata.py --tre After.tre --commit
```

Basin-block detection note: some projects have NO `BASINUUID` marker
anywhere in the `.tre` at all (not even in the modeling section), so
"BASIN <n> followed by BASINUUID" cannot be used to find the modeling
block. Both `wms_write_cn_tre.py` and `wms_write_lag_tcdata.py` now
find modeling-section basins by walking BACKWARD from each
`HECLOSS1CRVNBR_LS` (or `HECSCSTLAG`) occurrence to the nearest
preceding `BASIN <name>` line -- this is robust regardless of whether
`BASINUUID` is present. Separately, the true topology-tree section
(where TCDATA gets inserted) is identified by `BASIN <name>`
immediately followed by `OUTLET ...` (or an existing `TCDATA` block) --
do NOT assume "not followed by BASINUUID" means topology section, since
on a `BASINUUID`-less project that matches the modeling section too.

### Stage 3 -- Rain Gage coverage (only if it doesn't exist yet)

The rainfall shapefile should already be in hand from step 1 of the
"fixed order" workflow above -- don't re-ask for it here.

Check first: is there a "Rain Gage" (or similar) coverage already in
the project, and does `.tre` have populated `GAGES`/`NAME GageN`
entries? If not, run this BEFORE gage weighting.

**`.tre`-only GAGES block format -- CONFIRMED (2026-08-23), not a
guess.** Reverse-engineered by diffing a real WMS-authored `.tre`
(the user manually added a "Rain Gage" coverage in WMS's GUI from the
154-station rainfall shapefile, saved, and uploaded that file for
comparison against our pre-coverage version) against our version.
`scripts/wms_write_gages_weights.py` implements this confirmed
format -- use it instead of guessing:

```
GAGES
GAGECOVERAGE "Rain Gage"
NAME Gage1
RAINFALL <depth:.8f>
TOTSTORMSTATION 1
TEMPDISTSTATION 1
RECTYPE 2
GAGESERIESINDEX 2
NAME Gage2
RAINFALL <depth:.8f>
...                        (repeated once per gage)
ENDGAGES
```
- **`GageN` numbering = 1-indexed position in the shapefile's own
  record order** (not sorted, not by name) -- confirmed exact match
  on 3 independent gages (Gage10=="41114", Gage14=="A123",
  Gage23=="ASRM00320_A112") by cross-referencing weight values in the
  real file against our own Thiessen computation.
- `RAINFALL` = the depth value straight from the shapefile's rainfall
  field (`RP_100DDCC` on the reference project) for that station, to 8
  decimals.
- `TOTSTORMSTATION 1`, `TEMPDISTSTATION 1`, `RECTYPE 2`,
  `GAGESERIESINDEX 2` are constant across all 154 gages in the
  confirmed real file -- not varied per-gage, at least not on any
  project seen so far. CORRECTED 2026-11-27: they are NOT fixed -- only recording gages carry `TEMPDISTSTATION 1` / `RECTYPE 2` / `GAGESERIESINDEX 2`, plain gages are `0`/`0` with no series index (see "Headless rain-gage setup, end to end"). Old note: treat as fixed unless a future diff shows
  otherwise.
- Same run also writes basin-level `HECPTGAGEWEIGHTS`/
  `HECPRGAGEWEIGHTS` (format already confirmed, see Stage 4 below)
  using computed Thiessen weights, and resets `HECAVEPRECIP` to
  `0.00000000` for every basin that gets weights -- confirmed pattern
  in the real file: WMS computes precip from gage weights x RAINFALL
  at run time, not from the basin-average field, whenever
  HECPTGAGEWEIGHTS is populated.

```
python3 scripts/wms_write_gages_weights.py <project.tre> stations.json weights.json --dry-run
python3 scripts/wms_write_gages_weights.py <project.tre> stations.json weights.json --commit
```
(`stations.json`: list of `{"name":..., "depth":...}` in shapefile
record order. `weights.json`: `{basin_name: {station_name: fraction}}`
from a Thiessen computation -- see Stage 4's `wms_thiessen_gage_weights.py`
description for how to build this.)

**Full coverage, ALL THREE FILES -- CONFIRMED (2026-08-23).** The
`.wms` HDF5 coverage geometry and `.map` `RAINGAGEHEC`/`XYS` entries
are now also confirmed (second before/after diff, same method: the user
manually added the coverage in WMS, saved, uploaded the full
`.tre`+`.map`+`.wms` set). `scripts/wms_create_raingage_coverage.py`
writes all three together in one command -- use this instead of
`wms_write_gages_weights.py` alone when the project needs the coverage
to actually display in WMS (Project Explorer / map view), not just
compute correctly:

```
python3 scripts/wms_create_raingage_coverage.py \
    --tre <p.tre> --map <p.map> --wms <p.wms> \
    --stations stations.json --weights weights.json --epsg <EPSG> \
    --dry-run
... --commit
```

Confirmed format details:
- **`.map`**: a whole new `BEGCOV`...`ENDCOV` block appended after the
  existing coverage(s) -- `COVGUID <new-uuid>` / `COVNAME "Rain Gage"`
  / `COVELEV 0.000000` / `COVVISIBLE 1` / `COVATTS 11`, then one
  `POINT` / `XY <x> <y> 0.0` / `ID <n>` / `RAINGAGEHEC "Gage<n>"
  <depth> 2 1 1` / `XYS 2 241 "typeII-24hour"` + 241 time/fraction
  pairs / `END` block per gage (in the same 1-indexed order as the
  `.tre` GAGES block), then a `WKT [...]` / `HORIZ_UNITS 2` /
  `VERT_DATUM 0` / `VERT_UNITS 2` / `ENDCOV` footer. The `typeII-24hour`
  241-pair curve is NOT unique to the coverage -- it's copied verbatim
  from the same predefined curve library that already lives in the
  `.tre` near the top (`XYS 2 241 "typeII-24hour"`, alongside
  `typeI-24hour`/`typeIA-24hour`/etc.) -- read it from there, not from
  the `.map`, since a project with no coverage yet has no XYS blocks in
  its `.map` at all. The `WKT` line is also NOT always present in a
  `.map` (confirmed: the original pre-coverage `.map` in the reference
  project had none anywhere) -- extract one if present, else generate
  via `pyproj.CRS.from_epsg(<code>).to_wkt(version="WKT1_GDAL")`
  wrapped as `WKT [b'<wkt>']`.
- **`.wms`**: a new `Map Data/CoverageN` HDF5 group (N = next unused
  coverage number), attrs `Grouptype=b'Generic'`, datasets `GUID`
  (same GUID as the `.map`'s `COVGUID`), `Id` (arbitrary unused
  internal int), `Name=b'Rain Gage'`, `ReadAs=b'Coverage'`,
  `Visible=1`, `DefaultElev=0.0`, empty groups `Arc Groups`/`Arcs`/
  `Coordinates`/`Nodes`/`Polygons`/`Vertices` (point-only coverage,
  no arc/polygon geometry needed), and a `Points` group with `Id`
  (int32, 1..N), `X Locations`/`Y Locations`/`Z Locations` (float64,
  Z all 0.0). `Map Data/Number` increments by 1. **Confirmed:
  `RAINGAGEHEC`/`XYS` attribute data is NOT mirrored into the HDF5 at
  all** -- full tree diff against the reference project found nothing
  gage-related beyond the raw point geometry. Same pattern as
  Coverage1 (Drainage): `.wms` HDF5 stores geometry only, all
  attribute data lives in `.map` text.
- **Drawing Thiessen polygons needs no extra write.** Confirmed: the
  reference project's WMS-authored `.map` has no separate Thiessen
  polygon geometry anywhere (only 2 coverages total: Drainage, Rain
  Gage). WMS computes and renders Thiessen live from the gage points
  whenever the "Rain Thiessen" display option (Display Options > Map)
  is toggled on -- once the coverage above exists, that's automatic.
- **After writing, still recommend**: reopen in WMS, associate the
  coverage once (any basin's Rain Gage Properties -> Coverage: ->
  select "Rain Gage" instead of `<NONE>`), then run WMS's own native
  "Compute Gage Weights" for the authoritative final weights (this
  script's own computed Thiessen weights, via `--weights`, are a very
  close preview -- ~0.00003 agreement confirmed in Stage 4 -- but
  native compute is still the source of truth WMS itself will use).

**Superseded fallback, keep only if the above is somehow unavailable:**
`wms_write_precip_tre.py` writes a single IDW- or Thiessen-computed
average depth directly into each basin's `HECAVEPRECIP` field, no
GAGES block at all. This was the workaround used before the real
format was confirmed above -- prefer `wms_write_gages_weights.py` now
that the real format is known, since it preserves per-gage weight
detail or downstream editing in WMS itself, rather than collapsing to
one flat number per basin.

### Stage 4 -- Gage weighting: ASK, then be very careful about method

Ask explicitly whether to compute basin-to-gage weights, and whether
nearest-gage is enough or an area-weighted (Thiessen) approach is
needed -- check the spread of distances to the nearest few gages per
basin first (`scripts/wms_thiessen_gage_weights.py` prints this).
Thiessen (Voronoi-polygon-area-weighted) has now been confirmed as
The user's preferred default method when gages are dense relative to
basin size.

**Critical finding from a real project -- read before doing this
headlessly:**

The `.tre` weight-line format IS fully confirmed (reverse-engineered
from two real WMS-authored projects):
```
HECPTGAGEWEIGHTS <N>
2 <weight:.8f> <gage_name>      (repeated N times, sorted descending
                                  by weight; leading "2" is a WMS
                                  internal "resolved" state flag)
HECPRGAGEWEIGHTS 1
1 1.00000000 <top_weight_gage_name>
```
A true polygon-based Voronoi/Thiessen script now exists, is confirmed
working, and **lives in `scripts/`** (built and run on the reference
reference project, cross-validated against real WMS
native compute output -- see Stage 3 above):
`scripts/parse_map_geom.py` reconstructs each basin's actual polygon
by chaining `.map` ARC/NODE geometry per `POLYGONBASIN` block (handles
both curved arcs with `ARCVERTICES` and straight arcs without);
`scripts/wms_thiessen_gage_weights.py` builds a real Voronoi
tessellation of the gage points (scipy.spatial.Voronoi, clipped with
shapely) and intersects each basin polygon against the gage cells for
true area-weighted fractions -- not nearest/IDW. **Validated directly
against real WMS output**, not just sanity-checked: computed weights
for basins 14B/15B/16B/26B matched a real WMS-authored `.tre`'s native
`HECPTGAGEWEIGHTS` values to within ~0.00003 (e.g. basin 26B: computed
0.68113520/0.31886480 vs WMS's own 0.68116636/0.31883364). Use
`scripts/wms_write_gages_weights.py` to write both the GAGES block and
the computed weights into the `.tre` together (see Stage 3).
`scripts/wms_compute_gage_weights.py` (nearest/IDW, no basin polygon
geometry) still exists as a faster fallback preview method only.

**TESTED AND FALSIFIED (2026-08-24): `BASINUUID` presence alone does
NOT fix the dropdown.** Inserted fresh `uuid4()` values for all 15
basins' modeling-section `BASINUUID` fields (matching the exact
placement WMS itself uses) into a project that had never had the
Coverage association done -- dropdown still showed blank in WMS.
Additionally, WMS overwrites any self-authored `BASINUUID` with its
own freshly-generated one on the very first save regardless, so even
pre-seeding a plausible-looking value isn't reliable in principle,
separate from the empirical negative result. Don't retest this.

**CORRECTED (2026-08-24): the leading flag does NOT govern the
dropdown display -- retracted from earlier version of this note.**
Direct evidence: basin 14B (3-gage) showed flag `0` on all three
`HECPTGAGEWEIGHTS` lines, yet WMS's "HEC Gage Weights" dialog
displayed all three gage names correctly (`Gage10`, `Gage23`,
`Gage14`, weights intact) -- confirmed via live screenshot at the
exact moment the flag was `0` in the file on disk. Whatever the flag
actually signals (possibly a "resolved via native compute" marker
distinct from display), it is NOT what determines whether the
dropdown shows blank or a name. Don't use flag value as a diagnostic
for this anymore.

**SUPERSEDED 2026-11-27 -- see "Headless rain-gage setup, end to
end": the association IS stored in the `.tre` (`GAGECOVERAGE` line +
the `GAGES` list) and a headless write of it opened correctly in WMS.
The wms-bridge route below remains a fallback only.**

**CONFIRMED (2026-08-24): the actual fix is the project-wide
"Coverage:" association, and it is fully automatable via wms-bridge
-- no manual clicking needed from the user.** Exhaustive search (every
dataset AND every HDF5 group attribute in `.wms`, full `.tre`
modeling blocks, `.map`, `.sto`) found no byte anywhere that encodes
"coverage associated" -- yet the fix demonstrably survives a full
WMS close + relaunch + reopen, not just a same-session save/reload.
So it IS persisted somewhere, just not in any of the 4 tracked
project files -- likely a per-user WMS cache/settings location keyed
to the project GUID, not yet located. Practical upshot: don't try to
write this headlessly (there's nothing to write); instead drive it
live via wms-bridge every time:
```python
app = Application(backend="win32").connect(handle=<rain_gage_properties_hwnd>)
win = app.window(handle=<hwnd>)
combo = win.child_window(control_id=1020, class_name="ComboBox")
combo.select("Rain Gage")  # or whatever the coverage's name is
win.child_window(control_id=1, class_name="Button", title="OK").click()
```
Confirmed this works even when mouse/screen automation is unavailable
(`win.set_focus()` can fail with "no active desktop" in some remote
sessions) -- the win32 `ComboBox.select()` and `Button.click()` calls
don't need mouse movement or window focus, just the control handle.
Ask the user to have the "Rain Gage Properties" dialog already open (find
its hwnd via `wms_list_windows`/window enumeration) before running
this -- don't try to open the dialog chain yourself blind.

**Fixing a `0` flag** (if the flag itself needs fixing for some other
reason, e.g. before trusting an HMS export -- see above correction,
this is NOT what fixes the dropdown):
- Manually re-selecting the gage from the dropdown in WMS's own
  "HEC Gage Weights" dialog for that basin, clicking OK, and saving
  the project DOES fix it for most basins.
- One tested case (a 3-gage basin, the only 3+-gage basin in that
  project) stayed stuck at `0,0,0` even after: manual dropdown
  re-selection, deleting and re-adding all 3 rows manually, and a
  full WMS restart + reopen + redo. Root cause unconfirmed -- may be
  specific to 3+-row multi-gage basins, or to whichever basin is
  first in the Sub-basin list (both were true simultaneously for the
  stuck case, so it's not clear which factor mattered, if either).
- **The one thing that reliably fixed even the stuck case**: running
  WMS's own native "Compute Gage Weights" (Thiessen Polygon) from the
  Project Explorer (right-click the rain gage coverage), AFTER first
  properly associating the coverage (see below). This resolved flag
  `2` for every basin, including the previously-stuck one, on the
  first try.
- Before native compute works at all, the rain gage coverage's
  **"Coverage:" must be associated** via: open any basin's
  "HEC Gage Weights" dialog -> "Gages..." button -> "Rain Gage
  Properties" dialog -> "Coverage:" combo box (a real, automatable
  ComboBox, auto_id `"1020"` in one tested session -- confirm
  per-session since hwnds/ids can differ) -> select the rain gage
  coverage's name (e.g. "Rain Gage") instead of `<NONE>` -> OK. This
  is a **project-wide** setting, not per-basin -- doing it once while
  any one basin's dialog is open fixes name resolution for ALL
  basins' dropdowns immediately (confirmed: fixed display for the
  very next basin opened, without repeating the coverage step).
- After that coverage association, running WMS's native compute
  REPLACES whatever was in the `.tre` `HECPTGAGEWEIGHTS`/`GAGES`
  blocks -- including deleting the entire `GAGES` block (`NAME GageN`
  entries) if the coverage association step was redone, until compute
  repopulates it. This is normal/expected mid-workflow, not data
  loss -- the `.wms` HDF5 coverage (the actual 154-point geometry) is
  untouched throughout; only `.tre`'s text mirror of it gets cleared
  and rebuilt.

### Practical implication

Treat `wms_write_gage_weights.py` (headless write) as a fast
preview/estimate only, useful for showing the user expected numbers
before they run the real thing, and as a fallback ONLY if native
WMS compute is somehow unavailable. For a project the user will
actually run HEC-1/HMS on, always push for the native WMS compute
step as the final source of truth, and verify every basin's flag
is `2` afterward:

```python
import re
with open(path, encoding="utf-8", errors="replace") as f:
    content = f.read()
pattern = re.compile(r"BASIN (\S+)\n(?:(?!BASIN ).)*?HECPTGAGEWEIGHTS (\d+)\n((?:\d+ [\d.]+ \S+\n)*)", re.DOTALL)
for name, n, lines in pattern.findall(content):
    flags = [l.split()[0] for l in lines.strip().split("\n") if l.strip()]
    print(name, flags, "OK" if all(f=="2" for f in flags) else "UNRESOLVED")
```

On the one real project compared: native-WMS-Thiessen vs our
`shapely`-Voronoi-Thiessen matched exactly for all single-gage
basins, and were within ~0-8% for multi-gage basins (small basins
near a gage boundary had the largest gap, ~8%). Close enough to
trust our numbers as a sanity check, not close enough to skip the
native compute step for the file WMS will actually trust.

## Headless rain-gage setup, end to end -- CONFIRMED 2026-11-27 (second test 3-basin project)

This section SUPERSEDES the older notes above wherever they disagree
(coverage association "not stored anywhere", per-gage flags "constant",
`JOBUNITS` "legacy").

Evidence: the user saved three real WMS 11.3 states of one project
(`model before` -> `just add rain gauges` -> `after add gauge and
weights`), then a fourth after setting User Gage Weighting + native
Compute Gage Weights. All four were diffed (.tre line diff, .map line
diff, full HDF5 tree diff of .wms). A project built headlessly from
`model before` using the recipe below OPENED in WMS with the gages
listed and the Coverage association already resolved -- no manual
"Coverage:" click. A second headless build that also wrote the met
method and total-storm weights matched the user's WMS-saved file line for
line from the GAGES block to end of file (apart from values WMS
recomputes on save); check with the user whether that second build was
opened before calling it GUI-confirmed.

### What each GUI step writes

| GUI step | File change |
|---|---|
| Add Rain Gage coverage (from shapefile) | `.map`: new `BEGCOV` block, one `POINT` per gage with `RAINGAGEHEC "GageN" <depth> 0 1 0`. `.wms`: new `Map Data/CoverageN` group, `Map Data/Number` +1. `.tre`: NOTHING -- `GAGES`/`ENDGAGES` stays empty. |
| Rain Gage Properties -> Coverage: = Rain Gage | `.tre` only: `GAGECOVERAGE "Rain Gage"` + one entry per gage inside `GAGES`. Nothing in `.map`/`.wms`. |
| Make a gage a recording gage with a temporal distribution | `.map`: that gage's line becomes `RAINGAGEHEC "GageN" <depth> 2 1 1` followed by `XYS 2 241 "typeII-24hour"` + the curve pairs. `.tre`: that gage gets `TEMPDISTSTATION 1`, `RECTYPE 2`, `GAGESERIESINDEX 2`. |
| HEC Gage Weights: pick recording gage by hand | per basin `HECPRGAGEWEIGHTS 1` then `1 1.00000000 GageN` (leading flag `1` = picked manually in the dropdown). |
| Met model Precipitation = User Gage Weighting | one line in the HMS general block: `HMSMETUH` -> `HMSMETUSERGAGE`. |
| Native Compute Gage Weights (Thiessen) | per basin `HECPTGAGEWEIGHTS <N>` then `2 <weight:.8f> GageN` lines (flag `2` = native compute). `HECPRGAGEWEIGHTS` is left as it was. |
| HEC-1 Job Control: Computation units = Metric | `JOBUNITS 0` -> `JOBUNITS 1` in `HECJOBCONTROLBEGIN`. |
| Switch model HEC-1 -> HEC-HMS | `.tre`: `MT_HEC1TREEMODEL` -> `MT_HECHMSTREEMODEL`. `.wms`: `ProjectData/1DHydrologicModel` `Hec1` -> `HEC HMS`. |

### Per-gage flags are NOT constant

A plain gage is `0 1 0` in `.map` and `TOTSTORMSTATION 1` /
`TEMPDISTSTATION 0` / `RECTYPE 0` in `.tre`, with NO `GAGESERIESINDEX`
line and NO `XYS` block. Only gages actually used as recording gages
get `2 1 1` + `XYS` (map) and `TEMPDISTSTATION 1` / `RECTYPE 2` /
`GAGESERIESINDEX 2` (tre). In the 154-gage second test file exactly one gage
(the one used) had them; in test, 7 of 16. Writing every gage as
a recording gage (what `wms_create_raingage_coverage.py` and
`wms_write_gages_weights.py` currently do) is not what WMS writes and
is a candidate cause of the old blank-dropdown problem.

`GAGESERIESINDEX 2` is the XYS id of `typeII-24hour` in the `.tre`
curve library (`XYS 1` typeI-24hour, `2` typeII-24hour, `3`
typeIA-24hour, `4` typeIII-24hour, `5` typeII-48hour). Only Type II
has been observed; using another id + that curve's `XYS <id> <n>
"<name>"` header in the `.map` is an inference, test it once in WMS
before relying on it.

### Headless recipe (project has no rain gage coverage yet)

1. **Stations** in shapefile record order -> `Gage1..GageN`. The
   rainfall shapefile path is usually recorded in the `.wms` at
   `Generic Shapefiles/Files` -- look there before asking.
2. **Thiessen weights** per basin: `wms_thiessen_gage_weights.py`
   (matched native compute exactly on this project).
3. **Recording gage per basin** = its top-weight gage. Only those
   gages get the recording flags and the temporal curve.
4. **`.map`**: append the coverage block after the last `ENDCOV`
   (`BEGCOV` / `COVGUID` / `COVNAME "Rain Gage"` / `COVELEV 0.000000`
   / `COVVISIBLE 1` / `COVATTS 11` / points / `WKT ...` /
   `HORIZ_UNITS 2` / `VERT_DATUM 0` / `VERT_UNITS 2` / `ENDCOV`).
   Leave `ACTCOV` on the Drainage coverage. Keep CRLF.
5. **`.wms`**: `Map Data/CoverageN` exactly as WMS writes it:
   attr `Grouptype=[b'Generic']` on the group AND on each of
   `Arc Groups`/`Arcs`/`Nodes`/`Polygons`/`Vertices`/`Points`;
   a `Coordinates` group with attrs `Grouptype=[b'Coordinates']`,
   `HorizontalUnits=[2]`, `Version=[2]`, `VerticalDatum=[0]`,
   `VerticalUnits=[2]` (int32) and `WKT`; datasets `DefaultElev`
   (f8), `GUID`, `Id` (int32, unused), `Name`, `ReadAs`, `Visible`
   (int32); `Points/Id` int32 and `X/Y/Z Locations` f8. Strings are
   fixed-length, length+1 (null-terminated), gzip, chunk (1,); point
   arrays gzip, chunk (10,). Set `Map Data/Number`. If the project is
   renamed, also rewrite `Map File` and `Tree File`.
6. **`.tre`**: replace the empty `GAGES`/`ENDGAGES` with
   `GAGECOVERAGE "Rain Gage"` + per-gage entries (`NAME`, `RAINFALL
   %.8f`, `TOTSTORMSTATION 1`, then the plain or recording lines
   above); per basin write `HECPTGAGEWEIGHTS` (flag `2`, sorted by
   weight descending) and `HECPRGAGEWEIGHTS 1` / `1 1.00000000
   <recording gage>`; `HMSMETUH` -> `HMSMETUSERGAGE`.
7. **Model type + units**: `MT_HECHMSTREEMODEL` in `.tre`,
   `ProjectData/1DHydrologicModel = HEC HMS` in `.wms`, `JOBUNITS 1`.
8. Diff the result against the input and make sure only these lines
   changed. Do not reorder the curve library; WMS re-sorts it itself
   on its next save.

### Script gaps until the scripts are updated

- `wms_create_raingage_coverage.py` / `wms_write_gages_weights.py`:
  write every gage as a recording gage, and the `.wms` writer omits
  the `Grouptype` attrs, the `Coordinates` attrs/WKT and the
  fixed-length string dtypes. Follow the recipe above instead.
- `wms_switch_hms_metric.py`: changes only the `.tre`. Also set
  `ProjectData/1DHydrologicModel` in the `.wms` and `JOBUNITS 1`.
- No script yet writes `HMSMETUSERGAGE`.

### Still open -- do not present as confirmed

- **Units.** the user's workflow: choose HEC-1 in the Hydrologic Modeling
  Module, set Metric in HEC-1 Job Control, add gages, then switch to
  HEC-HMS; he reports units then need setting only once. In his saved
  files that writes `JOBUNITS 1` while `HMSBASINSI` and `HMSMETSI`
  stay `0`. Whether HMS then runs/exports in SI has not been checked
  in the HMS Job Control dialog or an export. Until it is, set
  `JOBUNITS 1` AND `HMSBASINSI 1` / `HMSMETSI 1`, and ask the user what
  the dialog shows.
- **Reach lengths on a unit switch**: all reaches in this project
  were zero-length, so it says nothing about the Stage 2b bug.
- **Multi-gage basins**: every basin here fell inside one Thiessen
  cell. Headless multi-row `HECPTGAGEWEIGHTS` is still unproven in
  the GUI; after such a write, check the HEC Gage Weights dialog.
- "Hydraulic Toolbox Units" (Calculators menu) leaves no trace in
  `.tre`/`.map`/`.wms`; it is an application setting.

## After any --commit or native WMS change

Always tell the user to reopen the project in WMS (closing first
without saving if already open) and visually confirm before running
any downstream hydrologic analysis.

### Stage 5 -- Exporting to HEC-HMS

**Confirmed trigger in WMS 11.3**: `Models -> HEC-HMS -> Save HMS
File...` (needs the Hydrologic Modeling Module active first, and
HEC-HMS selected from the module dropdown next to the macros toolbar).
This opens a plain Windows "Save File" dialog -- automate it the same
as any other (`auto_id="1148"` Edit for filename, `auto_id="1"`
Button for Save).

Do NOT assume the older Aquaveo WMS 10.0 tutorial's path ("right-click
Drainage Coverage Tree -> Save HMS File...") still applies -- checked
directly on a WMS 11.3 project and that tree node's context menu only
has "Save HEC-1 File...", no HMS option at all. Menu paths shift
across major versions; verify live rather than trusting old docs.

The export writes a full HEC-HMS project: `<name>.hms` (master),
`.basin` (Subbasin/Junction/Reach elements), `.control`
(start/end/timestep), `.met` (precipitation method + per-gage
`Total Precipitation`), `.gage` (DSS pathnames per gage), `.dss`
(time-series data), `.run`, `.sqlite`. Basin file format, confirmed
by direct inspection:
```
Subbasin: <name>
     Area: <sq mi, English units>
     Downstream: <next element name>
     LossRate: SCS
     Curve Number: <value>
     Transform: SCS
     Lag: <value, minutes>
     Baseflow: None
End:

Reach: <name>
     Downstream: <next element name>
     Route: <method, e.g. MuskingumCunge -- see HEC-HMS docs for the
            sub-fields it needs: reach length, slope, Manning's n,
            cross-section shape, bottom width, side slope>
End:
```

**Known failure mode, unconfirmed root cause -- test the fix below
before trusting an export.** On one real attempt, the exported
`.basin` file showed `Curve Number: 0.00`, `Lag: 0.0000` for every
subbasin and `Route: None` for every reach -- despite the `.tre`
having fully correct values (confirmed independently) and the live
"HMS Properties" dialog visually showing the right routing method
just beforehand. Leading hypothesis, NOT YET CONFIRMED: **the live
WMS session had the project open continuously since before any of
the headless/upload-based `.tre` corrections were made**, and WMS
does not auto-detect external changes to a file it already has open
in memory -- so the export reflected WMS's stale in-memory state
(matching the ORIGINAL pre-correction file), not the corrected file
sitting on disk.

**Protocol to follow, every time, before triggering HMS export:**
1. Make sure the corrected `.tre`/`.map`/`.wms` are actually saved at
   the exact path the live WMS session has open (check the window
   title bar).
2. In WMS: `File -> Open...` on that same path (or close the project
   first, then reopen) to force a reload from disk -- don't assume an
   already-open session picked up external edits.
3. Spot-check one basin's HMS Properties / Basin Time Computation
   dialog to confirm it shows real values (not 0/blank) before
   exporting -- same verification pattern used earlier for CN/Lag/L.
4. Only then run `Models -> HEC-HMS -> Save HMS File...`.
5. After export, immediately grep the `.basin` file for `Curve
   Number: 0.00` / `Lag: 0.0000` / `Route: None` -- if any appear on
   an element that should have real data, the reload step was missed
   or didn't take; don't hand the export to the user as final without
   this check.

If the reload protocol does NOT fix it on a future attempt, the
fallback is a direct-write script that generates `.basin`/`.met`/
`.control`/`.gage` straight from the corrected `.tre` (CN from
`HECLOSS1CRVNBR_LS`, Lag from `HECSCSTLAG`, reach routing from the
confirmed Muskingum-Cunge flag + corrected reach length, gage
depths/weights from what Stage 3/4 already computed) -- bypassing
WMS's own export entirely. Not yet built; the format above is enough
to build it from once needed.

## Confirmed (2026-08-24): opening a basin's HMS Properties dialog has side effects, even without touching Loss/Transform

Tested via a real before/after pair on the reference project (the user opened
basin 14B's HMS Properties dialog in WMS, saved, uploaded both
versions for diff). **Byte-level diff confirms, again, that Loss
Method / Transform Method selection itself writes NOTHING anywhere**
-- reinforces the existing finding above, now cross-checked live.

But simply opening that dialog for a basin DOES have real, confirmed
side effects:
- Writes a new `TCDATA`/`TCDATAVAR` block into the topology-tree
  section for that ONE basin only (L in meters -- NOT feet -- CN,
  and Y as a fraction -- NOT percent -- confirmed exact match against
  our independently-computed Stage 2 values for that basin). This is
  WMS's own internal TC cache, separate from the modeling-section
  `HECSCSTLAG` we write in Stage 2.
- Adds "delmarva" and "PRF_100" predefined XYS unit-hydrograph curves
  to the `.tre`'s curve library, even though neither is referenced by
  any basin -- looks like WMS just re-emits its full curve library on
  any save, unconfirmed if tied to the dialog specifically.
- **Resets that one basin's `HECPTGAGEWEIGHTS`/`HECPRGAGEWEIGHTS`
  resolution flag from `2` (resolved/computed) to `0`
  (unresolved/reset)** on every weight entry for that basin -- weight
  VALUES stay correct, only the flag changes. Other basins' flags,
  untouched by a dialog, stay at `2`. This means the verifier
  regex in the Gage weighting section (`all(f=='2' for f in flags)`)
  will flag ANY basin whose HMS Properties dialog the user opens as
  "UNRESOLVED" even though nothing about its actual weights broke --
  don't treat this as data loss. **Fix with
  `wms_reset_gage_flags.py <tre_path> --commit`** -- scans every
  basin's weight block, rewrites only the leading flag digit back to
  `2` for any basin not already all-`2`, leaves weight/gage values
  untouched. Dry-run (no `--commit`) reports which basins need it
  without writing. Always run this after the user sends back a
  WMS-touched save, even if he didn't mention opening dialogs --
  it's a no-op if nothing needs fixing.
- WMS also rounds `HECAVEPRECIP` to 2 decimal places on any save
  (confirmed across ALL basins, not just the opened one) -- expect
  this rounding on every WMS-touched save, harmless at this
  precision, just don't be surprised by the diff.
- A second consecutive save with NO further changes in WMS produced
  a byte-for-byte identical `.tre`/`.map` -- confirms the above are
  genuine one-time side effects of the dialog interaction, not
  ongoing per-save noise.

Practical implication: after the user manually sets Loss/Transform per
basin in WMS (unavoidable GUI step) and sends the saved files back,
always re-check the `HECPTGAGEWEIGHTS`/`HECPRGAGEWEIGHTS` flags with
the verifier regex (Stage 4 section) across ALL basins, not just the
ones with weight VALUE mismatches -- expect flags to be `0` for every
basin whose dialog he opened, purely as a side effect, and offer to
reset them to `2` if the weight values themselves are still correct.

## When something doesn't match

Don't force it through or guess a fix. Get a real WMS-authored
before/after pair for the specific thing that's wrong (ask the user
to make the one change manually in WMS and upload before+after), diff
it, and update the relevant script. Record anything newly confirmed
in this skill.
