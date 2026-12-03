"""
stac_display.py — how each El Niño STAC asset should be displayed.

Single source for the STAC `renders` written by export_stac_cogs.py and for the
layer guide built by export_stac_layer_guide.py. No third-party imports, so
both venvs can load it.

Palettes follow app/config/elnino.py so the catalog matches the dashboard.
`cmap` is the matching rio-tiler/TiTiler colormap name; `palette` is the same
ramp as hex stops (for legends and the Excel guide). Categorical layers give
`colors` per class value instead; None means transparent.
"""

GROUPS = {
    "main":     ("Main layers", "1F4E79"),
    "amounts":  ("Forecast amounts", "2E75B6"),
    "compound": ("Compound (rain + temperature)", "7030A0"),
    "classes":  ("Category maps", "548235"),
    "quality":  ("Quality and context", "7F6000"),
}

BRBG = ["#8c510a", "#dfc27d", "#f5f5f5", "#80cdc1", "#01665e"]
RDBU_R = ["#2166ac", "#92c5de", "#f7f7f7", "#f4a582", "#b2182b"]
PRGN = ["#7b3294", "#c2a5cf", "#f7f7f7", "#a6dba0", "#008837"]
YLGNBU = ["#f7f7d7", "#c7e9b4", "#41b6c4", "#2c7fb8", "#253494"]
RDYLBU_R = ["#313695", "#74add1", "#fee090", "#f46d43", "#a50026"]
DRY = ["#f7f0e4", "#e8d3a9", "#d2913c", "#a8641f", "#6b3a0a"]
WET = ["#cfe8ff", "#8fcbff", "#1d7bff", "#0654be", "#00357d"]
HOT = ["#f7f7f7", "#fee0b6", "#fdb863", "#e08214", "#b35806"]
COOL = ["#eef4fa", "#c6dbef", "#6baed6", "#2166ac", "#0b3d70"]
HOTDRY = ["#fdf0e6", "#f7c4a5", "#e8744f", "#b2182b", "#67000d"]
HOTWET = ["#f2eef7", "#d4c6e6", "#a687cc", "#6a51a3", "#3f2a6b"]
COOLDRY = ["#f1f6ec", "#d7e8c6", "#a9cc87", "#5a8a3c", "#2f4f1d"]
GREYS = ["#f7f7f7", "#cccccc", "#969696", "#636363", "#252525"]

SKILL_CLASSES = [(-1.0, 0.2, "#c94040", "Low (r < 0.2)"),
                 (0.2, 0.4, "#e8b84b", "Moderate (r 0.2-0.4)"),
                 (0.4, 1.0001, "#3d9e56", "Usable (r >= 0.4)")]

NO_SIGNAL_1 = "Below 0.33 = no signal (chance level); shows as the palest colour."
NO_SIGNAL_9 = "Below 0.11 = no signal (chance level is 1/9); shows as the palest colour."

DISPLAY = {
    "rain_p_below": dict(group="main", priority="Main", cmap="ylorbr", palette=DRY,
                         rescale=[0.33, 1], tip=NO_SIGNAL_1),
    "rain_p_above": dict(group="main", priority="Main", cmap="blues", palette=WET,
                         rescale=[0.33, 1], tip=NO_SIGNAL_1),
    "temp_p_above": dict(group="main", priority="Main", cmap="oranges", palette=HOT,
                         rescale=[0.33, 1],
                         tip=NO_SIGNAL_1 + " Near 1 over most of the tropics (warming vs a 1993-2016 baseline)."),
    "temp_p_below": dict(group="main", priority="Main", cmap="blues", palette=COOL,
                         rescale=[0.33, 1], tip=NO_SIGNAL_1),
    "enso_rain_anomaly_70pct": dict(group="main", priority="Main", cmap="brbg", palette=BRBG,
                                    rescale=[-200, 200],
                                    tip="Diverging: brown = drier, green = wetter. Mostly empty by design; nodata = no supported signal."),

    "rain_anom_mm": dict(group="amounts", priority="Supporting", cmap="brbg", palette=BRBG,
                         rescale=[-200, 200], tip="Diverging around 0. Full range -883 to +1880 mm, so values beyond +/-200 clamp."),
    "rain_fc_mean_mm": dict(group="amounts", priority="Supporting", cmap="ylgnbu", palette=YLGNBU,
                            rescale=[0, 1500], tip="Use the same scale as rain_clim_mean_mm so the two compare."),
    "rain_clim_mean_mm": dict(group="amounts", priority="Supporting", cmap="ylgnbu", palette=YLGNBU,
                              rescale=[0, 1500], tip="Same scale as rain_fc_mean_mm."),
    "temp_anom_c": dict(group="amounts", priority="Supporting", cmap="rdbu_r", palette=RDBU_R,
                        rescale=[-3, 3], tip="Diverging around 0 degC."),
    "temp_fc_mean_c": dict(group="amounts", priority="Supporting", cmap="rdylbu_r", palette=RDYLBU_R,
                           rescale=[-10, 40], tip="Same scale as temp_clim_mean_c."),
    "temp_clim_mean_c": dict(group="amounts", priority="Supporting", cmap="rdylbu_r", palette=RDYLBU_R,
                             rescale=[-10, 40], tip="Same scale as temp_fc_mean_c."),

    "compound_p_hotdry": dict(group="compound", priority="Main", cmap="reds", palette=HOTDRY,
                              rescale=[0.11, 0.6], tip=NO_SIGNAL_9),
    "compound_p_hotwet": dict(group="compound", priority="Supporting", cmap="purples", palette=HOTWET,
                              rescale=[0.11, 0.6], tip=NO_SIGNAL_9),
    "compound_p_cooldry": dict(group="compound", priority="Supporting", cmap="greens", palette=COOLDRY,
                               rescale=[0.11, 0.6], tip=NO_SIGNAL_9),
    "compound_p_coolwet": dict(group="compound", priority="Supporting", cmap="blues", palette=COOL,
                               rescale=[0.11, 0.6], tip=NO_SIGNAL_9),

    "rain_cat": dict(group="classes", priority="Supporting",
                     colors={0: None, 1: "#d2913c", 3: "#1d7bff"},
                     tip="Fixed 50% cut-off, dry mask not applied. 0 = transparent."),
    "temp_cat": dict(group="classes", priority="Supporting",
                     colors={0: None, 1: "#2166ac", 3: "#b2182b"},
                     tip="Fixed 50% cut-off. 0 = transparent."),
    "compound_cat": dict(group="classes", priority="Supporting",
                         colors={0: None, 1: "#b2182b", 2: "#2166ac", 3: "#6a51a3", 4: "#5a8a3c"},
                         tip="Most likely compound class if it reaches 25%. 0 = transparent."),
    "enso_mask": dict(group="classes", priority="Supporting",
                      colors={-1: "#8c510a", 0: None, 1: "#01665e"}, expression="b1+1",
                      tip="Values are -1/0/+1; the render shifts them to 0/1/2 because TiTiler colormaps need non-negative keys. 0.5 degree grid."),

    "rain_skill_r": dict(group="quality", priority="Supporting", cmap="prgn", palette=PRGN,
                         rescale=[-1, 1], skill_classes=True,
                         tip="Nodata = not assessed (ocean, beyond 50N/50S), not 'no skill'. Extra render: 3 classes at 0.2 / 0.4."),
    "temp_skill_r": dict(group="quality", priority="Supporting", cmap="prgn", palette=PRGN,
                         rescale=[-1, 1], skill_classes=True,
                         tip="Optimistic: ERA5-Land shares model lineage with SEAS5. Extra render: 3 classes at 0.2 / 0.4."),
    "rain_skill_p": dict(group="quality", priority="Analysis", cmap="greys_r", palette=GREYS[::-1],
                         rescale=[0, 0.2], tip="Not usually displayed. Low p = significant correlation."),
    "temp_skill_p": dict(group="quality", priority="Analysis", cmap="greys_r", palette=GREYS[::-1],
                         rescale=[0, 0.2], tip="Not usually displayed."),
    "rain_dry_mask": dict(group="quality", priority="Analysis",
                          colors={0: "#c94040", 1: None},
                          tip="Overlay: red where rainfall is too low for terciles to mean anything (grey out rain and compound layers there)."),
    "compound_dependence_ratio": dict(group="quality", priority="Analysis", cmap="rdbu_r", palette=RDBU_R,
                                      rescale=[-1, 1], expression="log(b1)/log(2)",
                                      tip="Rendered as log2(ratio) so independence (1.0) sits at the neutral midpoint; +1 = twice as likely as independent."),
    "compound_p_dry_marginal": dict(group="quality", priority="Analysis", cmap="ylorbr", palette=DRY,
                                    rescale=[0.33, 1], tip="Nearly identical to rain_p_below; kept for analysis."),
    "compound_p_hot_marginal": dict(group="quality", priority="Analysis", cmap="oranges", palette=HOT,
                                    rescale=[0.33, 1], tip="Member-aligned hot probability; kept for analysis."),
    "rain_p_normal": dict(group="quality", priority="Analysis", cmap="greys", palette=GREYS,
                          rescale=[0.33, 1], tip="Rarely displayed: what is left after dry and wet."),
    "temp_p_normal": dict(group="quality", priority="Analysis", cmap="greys", palette=GREYS,
                          rescale=[0.33, 1], tip="Rarely displayed."),
}


def _rgba(hex_or_none):
    if hex_or_none is None:
        return [0, 0, 0, 0]
    h = hex_or_none.lstrip("#")
    return [int(h[i:i + 2], 16) for i in (0, 2, 4)] + [255]


def renders(name, title):
    """STAC render-extension entries (key -> render object) for one asset."""
    d = DISPLAY[name]
    r = {"title": title, "assets": [name]}
    if "colors" in d:
        offset = 1 if d.get("expression") == "b1+1" else 0
        r["colormap"] = {str(v + offset): _rgba(c) for v, c in d["colors"].items()}
        r["resampling"] = "nearest"
    else:
        r["colormap_name"] = d["cmap"]
        r["rescale"] = [d["rescale"]]
        r["resampling"] = "bilinear"
    if d.get("expression"):
        r["expression"] = d["expression"]
    out = {name: r}
    if d.get("skill_classes"):
        out[f"{name}_classes"] = {
            "title": f"{title} (classified)", "assets": [name], "resampling": "nearest",
            "expression": "where(b1>=0.4,2,where(b1>=0.2,1,0))",
            "colormap": {str(i): _rgba(c) for i, (_, _, c, _) in enumerate(SKILL_CLASSES)}}
    return out
