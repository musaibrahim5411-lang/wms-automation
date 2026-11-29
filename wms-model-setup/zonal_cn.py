import sys, json, os
res = {"ok": False, "log": []}
def log(m): res["log"].append(str(m))
polys_path, raster_in, wms_path, out_path = sys.argv[1:5]
try:
    import arcpy, numpy as np
    arcpy.env.overwriteOutput = True
    P = json.load(open(polys_path))
    r = raster_in
    ok = arcpy.Exists(r) and arcpy.Describe(r).dataType in ("RasterDataset", "RasterBand", "RasterLayer", "MosaicDataset")
    if not ok:
        if os.path.isdir(r):
            arcpy.env.workspace = r
            c = arcpy.ListRasters() or []
            if len(c) != 1:
                raise Exception("The folder has %d rasters (%s). Give the path of one raster." % (len(c), ", ".join(c[:10])))
            r = os.path.join(r, c[0]); log("Raster found in the folder: " + c[0])
        else:
            raise Exception("Raster not found: " + raster_in)
    R = arcpy.Raster(r); rsr = R.spatialReference
    log("Raster: %s, %d x %d cells of %.2f, CRS %s" % (r, R.width, R.height, R.meanCellWidth, rsr.name))
    psr = None
    try:
        import h5py
        with h5py.File(wms_path, "r") as f:
            w = f["Coordinate System"].attrs["WKT"][0]
            w = w.decode() if isinstance(w, bytes) else str(w)
        psr = arcpy.SpatialReference(); psr.loadFromString(w); log("Project CRS from .wms: " + psr.name)
    except Exception as e:
        psr = rsr; log("Could not read the project CRS from the .wms (%s); assuming the raster CRS." % e)
    gdb = arcpy.env.scratchGDB
    fc = os.path.join(gdb, "wms_basins")
    arcpy.management.CreateFeatureclass(gdb, "wms_basins", "POLYGON", spatial_reference=psr)
    arcpy.management.AddField(fc, "BASIN", "TEXT", field_length=64)
    with arcpy.da.InsertCursor(fc, ["BASIN", "SHAPE@"]) as cur:
        for name, ring in P.items():
            cur.insertRow([name, arcpy.Polygon(arcpy.Array([arcpy.Point(x, y) for x, y in ring]), psr)])
    zfc = fc
    if psr.name != rsr.name:
        zfc = os.path.join(gdb, "wms_basins_r"); arcpy.management.Project(fc, zfc, rsr); log("Basins projected to the raster CRS.")
    ext = arcpy.Describe(zfc).extent; rx = R.extent
    if ext.XMax < rx.XMin or ext.XMin > rx.XMax or ext.YMax < rx.YMin or ext.YMin > rx.YMax:
        raise Exception("The basins do not overlap the raster. Check the raster and the project coordinate systems.")
    out = {}
    try:
        if arcpy.CheckOutExtension("Spatial") != "CheckedOut":
            raise Exception("Spatial Analyst is not available")
        tbl = os.path.join(gdb, "wms_zs"); arcpy.env.snapRaster = r
        arcpy.sa.ZonalStatisticsAsTable(zfc, "BASIN", r, tbl, "DATA", "ALL")
        for row in arcpy.da.SearchCursor(tbl, ["BASIN", "COUNT", "MIN", "MAX", "MEAN"]):
            out[row[0]] = dict(count=int(row[1]), min=float(row[2]), max=float(row[3]), mean=float(row[4]))
        method = "Zonal Statistics as Table"
    except Exception as e:
        log("Zonal Statistics did not run (%s); using the numpy method, which needs no Spatial Analyst." % e)
        arcpy.management.AddField(zfc, "ZID", "LONG"); ids = {}
        with arcpy.da.UpdateCursor(zfc, ["OID@", "ZID", "BASIN"]) as cur:
            for row in cur:
                row[1] = row[0] + 1; ids[row[1]] = row[2]; cur.updateRow(row)
        b = 2 * R.meanCellWidth
        arcpy.env.snapRaster = r; arcpy.env.cellSize = r; arcpy.env.outputCoordinateSystem = rsr
        arcpy.env.extent = arcpy.Extent(ext.XMin - b, ext.YMin - b, ext.XMax + b, ext.YMax + b)
        zr = os.path.join(arcpy.env.scratchFolder, "wms_zones.tif")
        arcpy.conversion.PolygonToRaster(zfc, "ZID", zr, "CELL_CENTER", "NONE", r)
        Z = arcpy.Raster(zr)
        za = arcpy.RasterToNumPyArray(zr, nodata_to_value=0)
        ca = arcpy.RasterToNumPyArray(r, arcpy.Point(Z.extent.XMin, Z.extent.YMin), za.shape[1], za.shape[0]).astype("float64")
        nd = R.noDataValue
        for z, n in ids.items():
            v = ca[za == z]
            if nd is not None: v = v[v != nd]
            v = v[np.isfinite(v)]
            if v.size: out[n] = dict(count=int(v.size), min=float(v.min()), max=float(v.max()), mean=float(v.mean()))
        method = "numpy (no Spatial Analyst)"
    missing = [n for n in P if n not in out]
    if missing: log("No CN cells for: " + ", ".join(missing))
    res.update(ok=True, method=method, raster=r, values=out)
except Exception as e:
    res["error"] = str(e)
with open(out_path, "w") as f:
    json.dump(res, f)
