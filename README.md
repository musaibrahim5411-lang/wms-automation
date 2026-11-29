# WMS automation with Claude

Tools I built with Claude to set up Aquaveo WMS hydrology models without clicking through every dialog: rain gage coverage, Thiessen gage weights, Curve Number from ArcGIS zonal statistics, SCS lag time, unit fixes, and a verified final model.

I set the hydrology logic and checked the results on real projects; Claude wrote the Python underneath.

## What's in this repository

| Folder / file | What it is |
|---|---|
| `wms-skill/` | Claude skill (`SKILL.md` + `scripts/`) for editing WMS `.tre` / `.map` / `.wms` files directly: CN, TCDATA and SCS lag, rain gage coverage, Thiessen weights, metric switch, reach-length fix. |
| `wms-model-setup/` | The processing engine behind the WMS Model Setup app: `wms_engine.py` builds and verifies the final model in one run; `zonal_cn.py` computes the mean CN per basin from a raster. |
| `SETUP_GUIDE.html` | Step-by-step install and setup guide. |

For running arcpy from Claude, see [arcgis-bridge](https://github.com/musaibrahim5411-lang/arcgis-bridge).

## Requirements

- Windows, Aquaveo WMS 11.x, ArcGIS Pro 3.x
- ArcGIS Pro's Python environment `arcgispro-py3` (includes arcpy, numpy, scipy, h5py)
- For the skill scripts outside ArcGIS: Python 3 with numpy, scipy, shapely, pyproj, h5py

## wms_engine.py: run it on its own

```
python wms_engine.py job.json result.json
```

`job.json` holds the project path (`wmsPath`), the rain gage rows (`st.rows`: name, x, y, depth; plus `st.prjWkt` if they are not in the project's coordinate system), the storm distribution name (e.g. `typeII-24hour`) and the CN source (`cn.mode` = `wms`, or `cn.values` from zonal statistics). The final model is written to a new folder `Final Model - <project>` next to the project folder; the original files are not changed. Progress is printed as `@@PROGRESS <step> <label>`, and the checks it ran are in `result.json`.

## Limits

- Loss and Transform method selection, and reach routing, are still set by hand in WMS (the method choice is not stored in the project files).
- Only storm distributions already in the project's curve library are supported.
- `SKILL.md` also mentions `wms_write_tcdata_from_tre.py` and `wms_compute_gage_weights.py`, which are not in this repository yet. `wms-model-setup/wms_engine.py` covers the same steps (SCS lag from the `.map` slope and Thiessen gage weights).
- Verified on real WMS 11.3 projects; always open the result in WMS and check a basin's Compute Lag Time and HEC Gage Weights before using it.

Use at your own risk; keep a copy of your original project.
