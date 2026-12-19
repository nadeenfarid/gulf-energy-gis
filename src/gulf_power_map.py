"""Gulf electricity infrastructure: a small, reproducible GIS analysis.

Questions
---------
1. Where is installed power capacity located across the GCC countries, and from which fuels?
2. How is the UAE's capacity distributed across the seven emirates (spatial join plants -> emirates)?
3. How much capacity lies within 100 km of Abu Dhabi city (buffer analysis in a projected CRS)?

Outputs (in outputs/)
---------------------
- maps/gcc_power_plants_by_fuel.png   static map, plants sized by capacity, coloured by fuel
- maps/uae_capacity_by_emirate.png    choropleth of installed capacity per emirate + plants
- maps/gcc_capacity_mix.png           installed capacity by country and fuel
- gulf_power_plants_interactive.html  interactive web map (Folium / Leaflet)
- gulf_energy.gpkg                    GeoPackage (plants, emirates, buffer) - open it in QGIS
- tables/*.csv, tables/data_quality.txt

Usage:  python src/download_data.py && python src/gulf_power_map.py
"""
from __future__ import annotations

from pathlib import Path

import folium
import geopandas as gpd
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
from matplotlib.lines import Line2D
from matplotlib_scalebar.scalebar import ScaleBar

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
PROCESSED = ROOT / "data" / "processed"
OUT = ROOT / "outputs"
MAPS, TABLES = OUT / "maps", OUT / "tables"

GCC = {"ARE": "United Arab Emirates", "SAU": "Saudi Arabia", "QAT": "Qatar",
       "KWT": "Kuwait", "BHR": "Bahrain", "OMN": "Oman"}
FUEL_COLOURS = {"Gas": "#2b6cb0", "Oil": "#4a4a4a", "Solar": "#f2a900"}

WGS84 = "EPSG:4326"
GCC_CRS = "EPSG:32639"   # UTM zone 39N: metres, suitable for the Arabian Peninsula
UAE_CRS = "EPSG:32640"   # UTM zone 40N: metres, suitable for the UAE

ABU_DHABI_CITY = (54.3773, 24.4539)   # lon, lat
BUFFER_KM = 100

SOURCE_NOTE = ("Data: WRI Global Power Plant Database v1.3.0 (CC BY 4.0); "
               "boundaries: Natural Earth 1:10m (public domain).")


# --------------------------------------------------------------------------- #
# 1. Load and clean
# --------------------------------------------------------------------------- #
def load_plants(log: list[str]) -> gpd.GeoDataFrame:
    """Read the WRI database, keep GCC plants, run quality checks, return points in WGS84."""
    df = pd.read_csv(RAW / "global_power_plant_database.csv", low_memory=False)
    df = df[df["country"].isin(GCC)].copy()
    log.append(f"GCC plants in source file: {len(df)}")

    cols = ["gppd_idnr", "country", "name", "primary_fuel", "capacity_mw",
            "commissioning_year", "latitude", "longitude", "year_of_capacity_data"]
    df = df[cols]

    # Quality checks -------------------------------------------------------- #
    n_dupes = df.duplicated("gppd_idnr").sum()
    n_no_coords = df[["latitude", "longitude"]].isna().any(axis=1).sum()
    n_bad_capacity = (df["capacity_mw"] <= 0).sum()
    n_no_year = df["commissioning_year"].isna().sum()
    log += [f"duplicate plant IDs: {n_dupes}",
            f"plants without coordinates: {n_no_coords}",
            f"plants with capacity <= 0 MW: {n_bad_capacity}",
            f"plants without commissioning year: {n_no_year} (kept; year not used in maps)"]
    df = df.drop_duplicates("gppd_idnr")
    df = df.dropna(subset=["latitude", "longitude"])
    df = df[df["capacity_mw"] > 0]

    # Clean stray characters in names (e.g. 'MBRSP} II' -> 'MBRSP II')
    df["name"] = df["name"].str.replace(r"[{}]", "", regex=True).str.strip()

    gdf = gpd.GeoDataFrame(df, geometry=gpd.points_from_xy(df.longitude, df.latitude), crs=WGS84)
    log.append(f"plants kept after cleaning: {len(gdf)}")
    return gdf


def load_boundaries() -> tuple[gpd.GeoDataFrame, gpd.GeoDataFrame]:
    countries = gpd.read_file(RAW / "ne_10m_admin_0_countries.geojson",
                              columns=["ADM0_A3", "NAME"]).to_crs(WGS84)
    admin1 = gpd.read_file(RAW / "ne_10m_admin_1_states_provinces.geojson",
                           columns=["name", "adm0_a3", "iso_3166_2"]).to_crs(WGS84)
    emirates = admin1[(admin1["adm0_a3"] == "ARE") & admin1["iso_3166_2"].str.match(r"^AE-[A-Z]{2}$")].copy()
    emirates = emirates.rename(columns={"name": "emirate"})
    # Natural Earth spellings -> common English spellings
    emirates["emirate"] = emirates["emirate"].replace({
        "Dubay": "Dubai", "Fujayrah": "Fujairah", "Ras Al Khaymah": "Ras Al Khaimah",
        "Umm Al Qaywayn": "Umm Al Quwain"})
    return countries, emirates[["emirate", "iso_3166_2", "geometry"]]


# --------------------------------------------------------------------------- #
# 2. Analysis
# --------------------------------------------------------------------------- #
def capacity_by_country(plants: gpd.GeoDataFrame) -> pd.DataFrame:
    table = (plants.pivot_table(index="country", columns="primary_fuel", values="capacity_mw",
                                aggfunc="sum", fill_value=0)
             .rename(index=GCC))
    table["Total MW"] = table.sum(axis=1)
    table = table.round(0)
    table["Solar share %"] = (100 * table.get("Solar", 0) / table["Total MW"]).round(1)
    return table.sort_values("Total MW", ascending=False)


def capacity_by_emirate(plants: gpd.GeoDataFrame, emirates: gpd.GeoDataFrame,
                        log: list[str]) -> gpd.GeoDataFrame:
    """Spatial join: assign each UAE plant to the emirate polygon that contains it."""
    uae_plants = plants[plants["country"] == "ARE"]
    joined = gpd.sjoin(uae_plants, emirates, how="left", predicate="within")
    unmatched = joined["emirate"].isna().sum()
    if unmatched:
        # Coastal plants can fall just outside a generalised coastline: snap to nearest emirate
        fix = gpd.sjoin_nearest(uae_plants.loc[joined["emirate"].isna()].to_crs(UAE_CRS),
                                emirates.to_crs(UAE_CRS), how="left")
        joined.loc[fix.index, "emirate"] = fix["emirate"].values
    log.append(f"UAE plants outside emirate polygons, snapped to nearest emirate: {unmatched}")

    summary = (joined.groupby("emirate")
               .agg(plants=("gppd_idnr", "count"), capacity_mw=("capacity_mw", "sum"),
                    solar_mw=("capacity_mw", lambda s: s[joined.loc[s.index, "primary_fuel"] == "Solar"].sum()))
               .reset_index())
    out = emirates.merge(summary, on="emirate", how="left").fillna({"plants": 0, "capacity_mw": 0, "solar_mw": 0})
    out["plants"] = out["plants"].astype(int)
    out["capacity_gw"] = (out["capacity_mw"] / 1000).round(2)
    return out


def buffer_analysis(plants: gpd.GeoDataFrame) -> tuple[gpd.GeoDataFrame, pd.DataFrame]:
    """Capacity within BUFFER_KM of Abu Dhabi city, measured in metres (UTM 40N)."""
    centre = gpd.GeoSeries(gpd.points_from_xy([ABU_DHABI_CITY[0]], [ABU_DHABI_CITY[1]]), crs=WGS84)
    buffer = gpd.GeoDataFrame({"name": [f"{BUFFER_KM} km from Abu Dhabi city"]},
                              geometry=centre.to_crs(UAE_CRS).buffer(BUFFER_KM * 1000), crs=UAE_CRS)
    uae = plants[plants["country"] == "ARE"].to_crs(UAE_CRS)
    inside = uae[uae.within(buffer.geometry.iloc[0])]
    stats = pd.DataFrame({
        "metric": ["plants within buffer", "capacity within buffer (MW)", "share of UAE capacity (%)"],
        "value": [len(inside), round(inside["capacity_mw"].sum()),
                  round(100 * inside["capacity_mw"].sum() / uae["capacity_mw"].sum(), 1)]})
    return buffer.to_crs(WGS84), stats


# --------------------------------------------------------------------------- #
# 3. Maps
# --------------------------------------------------------------------------- #
def _north_arrow(ax, x=0.96):
    ax.annotate("N", xy=(x, 0.95), xytext=(x, 0.86), xycoords="axes fraction",
                ha="center", va="center", fontsize=12, fontweight="bold",
                arrowprops=dict(facecolor="black", width=4, headwidth=10))


def _size(mw):
    return (mw / 15).clip(lower=8)


def _fuel_legend(ax, title="Primary fuel / capacity"):
    handles = [Line2D([], [], marker="o", ls="", color=c, markeredgecolor="white", markersize=9, label=f)
               for f, c in FUEL_COLOURS.items()]
    for mw in (500, 2000, 5000):
        handles.append(Line2D([], [], marker="o", ls="", color="#bbbbbb", markeredgecolor="#666666",
                              markersize=(_size(pd.Series([mw])).iloc[0]) ** 0.5, label=f"{mw:,} MW"))
    ax.legend(handles=handles, title=title, loc="lower left", frameon=True, fontsize=8, title_fontsize=9)


def map_gcc(plants, countries, path):
    gcc = countries[countries["ADM0_A3"].isin(GCC)].to_crs(GCC_CRS)
    xmin, ymin, xmax, ymax = gcc.total_bounds
    pad = 150_000
    fig, ax = plt.subplots(figsize=(11, 9))
    countries.to_crs(GCC_CRS).plot(ax=ax, color="#efefef", edgecolor="#bdbdbd", linewidth=0.5)
    gcc.plot(ax=ax, color="#e3ece4", edgecolor="#7a7a7a", linewidth=0.7)
    pts = plants.to_crs(GCC_CRS).sort_values("capacity_mw", ascending=False)
    for fuel, colour in FUEL_COLOURS.items():
        sub = pts[pts["primary_fuel"] == fuel]
        ax.scatter(sub.geometry.x, sub.geometry.y, s=_size(sub["capacity_mw"]), c=colour,
                   alpha=0.75, edgecolor="white", linewidth=0.5, zorder=3)
    ax.set_xlim(xmin - pad, xmax + pad); ax.set_ylim(ymin - pad, ymax + pad)
    ax.set_title("Power plants in the GCC countries by primary fuel and installed capacity", fontsize=13)
    ax.set_axis_off()
    ax.add_artist(ScaleBar(1, units="m", location="lower right", box_alpha=0.7))
    _north_arrow(ax); _fuel_legend(ax)
    fig.text(0.01, 0.01, SOURCE_NOTE + " Projection: UTM 39N.", fontsize=7, color="#555555")
    fig.savefig(path, dpi=200, bbox_inches="tight"); plt.close(fig)


def map_uae(plants, emirate_summary, buffer, path):
    em = emirate_summary.to_crs(UAE_CRS)
    pts = plants[plants["country"] == "ARE"].to_crs(UAE_CRS)
    fig, ax = plt.subplots(figsize=(11, 8.5))
    em.plot(ax=ax, column="capacity_gw", cmap="Purples", edgecolor="#555555", linewidth=0.7,
            legend=True, legend_kwds={"label": "Installed capacity per emirate (GW)", "orientation": "horizontal", "shrink": 0.45, "pad": 0.01, "aspect": 30})
    buffer.to_crs(UAE_CRS).boundary.plot(ax=ax, color="#c0392b", linestyle="--", linewidth=1.2)
    for fuel, colour in FUEL_COLOURS.items():
        sub = pts[pts["primary_fuel"] == fuel]
        ax.scatter(sub.geometry.x, sub.geometry.y, s=_size(sub["capacity_mw"]), c=colour,
                   alpha=0.85, edgecolor="white", linewidth=0.6, zorder=3)
    # Large emirates labelled in place; small northern emirates labelled at the side with leader lines
    xmax = em.total_bounds[2]
    side = em[~em["emirate"].isin(["Abu Dhabi", "Dubai"])].copy()
    side["y"] = side.geometry.representative_point().y
    side = side.sort_values("y", ascending=False)
    y0 = side["y"].max() + 40_000
    for i, (_, r) in enumerate(side.iterrows()):
        p = r.geometry.representative_point()
        ax.annotate(f"{r['emirate']}: {r['capacity_gw']:.1f} GW", xy=(p.x, p.y),
                    xytext=(xmax + 40_000, y0 - i * 32_000), fontsize=8, va="center",
                    arrowprops=dict(arrowstyle="-", color="#777777", lw=0.6))
    for _, r in em[em["emirate"].isin(["Abu Dhabi", "Dubai"])].iterrows():
        p = r.geometry.representative_point()
        ax.annotate(f"{r['emirate']}\n{r['capacity_gw']:.1f} GW", (p.x, p.y), ha="center", fontsize=8.5,
                    bbox=dict(boxstyle="round,pad=0.25", fc="white", ec="none", alpha=0.8))
    xmin, ymin, _, ymax = em.total_bounds
    ax.set_xlim(xmin - 20_000, xmax + 230_000); ax.set_ylim(ymin - 20_000, ymax + 30_000)
    ax.set_title("UAE: installed power capacity by emirate (spatial join of plants to emirates)", fontsize=12)
    ax.set_axis_off()
    ax.add_artist(ScaleBar(1, units="m", location="lower right", box_alpha=0.7))
    _north_arrow(ax, x=0.62); _fuel_legend(ax)
    ax.text(0.01, 0.98, f"Red dashed line: {BUFFER_KM} km around Abu Dhabi city", transform=ax.transAxes,
            ha="left", va="top", fontsize=8.5, color="#c0392b")
    fig.text(0.01, 0.01, SOURCE_NOTE + " Projection: UTM 40N.", fontsize=7, color="#555555")
    fig.savefig(path, dpi=200, bbox_inches="tight"); plt.close(fig)


def chart_mix(table, path):
    fuels = [f for f in FUEL_COLOURS if f in table.columns]
    data = table[fuels] / 1000
    ax = data.plot(kind="barh", stacked=True, color=[FUEL_COLOURS[f] for f in fuels],
                   figsize=(9, 4.5), edgecolor="white")
    ax.invert_yaxis(); ax.set_xlabel("Installed capacity (GW)"); ax.set_ylabel("")
    ax.set_title("Installed capacity by country and primary fuel")
    ax.legend(title="Primary fuel", frameon=False)
    for spine in ("top", "right"):
        ax.spines[spine].set_visible(False)
    plt.figtext(0.01, -0.02, SOURCE_NOTE, fontsize=7, color="#555555")
    plt.savefig(path, dpi=200, bbox_inches="tight"); plt.close()


def web_map(plants, emirate_summary, buffer, path):
    m = folium.Map(location=[24.5, 51.5], zoom_start=5, tiles="OpenStreetMap")
    folium.GeoJson(emirate_summary[["emirate", "capacity_gw", "plants", "geometry"]], name="UAE emirates",
                   style_function=lambda f: {"fillColor": "#9ecae1", "color": "#555555", "weight": 1, "fillOpacity": 0.3},
                   tooltip=folium.GeoJsonTooltip(fields=["emirate", "capacity_gw", "plants"],
                                                 aliases=["Emirate", "Capacity (GW)", "Plants"])).add_to(m)
    folium.GeoJson(buffer, name=f"{BUFFER_KM} km buffer",
                   style_function=lambda f: {"color": "#c0392b", "weight": 2, "dashArray": "6", "fill": False}).add_to(m)
    layer = folium.FeatureGroup(name="Power plants").add_to(m)
    for _, r in plants.iterrows():
        folium.CircleMarker(
            location=[r.latitude, r.longitude], radius=max(3, (r.capacity_mw ** 0.5) / 5),
            color=FUEL_COLOURS.get(r.primary_fuel, "#888888"), fill=True, fill_opacity=0.75, weight=1,
            tooltip=f"{r['name']} ({GCC[r.country]}) - {r.primary_fuel}, {r.capacity_mw:,.0f} MW").add_to(layer)
    folium.LayerControl().add_to(m)
    m.save(path)


# --------------------------------------------------------------------------- #
def main() -> None:
    for d in (PROCESSED, MAPS, TABLES):
        d.mkdir(parents=True, exist_ok=True)
    log: list[str] = []

    plants = load_plants(log)
    countries, emirates = load_boundaries()
    plants.drop(columns="geometry").to_csv(PROCESSED / "gcc_power_plants.csv", index=False)

    mix = capacity_by_country(plants)
    em_summary = capacity_by_emirate(plants, emirates, log)
    buffer, buffer_stats = buffer_analysis(plants)

    mix.to_csv(TABLES / "capacity_by_country_and_fuel.csv")
    em_summary.drop(columns="geometry").sort_values("capacity_mw", ascending=False) \
        .to_csv(TABLES / "uae_capacity_by_emirate.csv", index=False)
    buffer_stats.to_csv(TABLES / "abu_dhabi_buffer_analysis.csv", index=False)

    map_gcc(plants, countries, MAPS / "gcc_power_plants_by_fuel.png")
    map_uae(plants, em_summary, buffer, MAPS / "uae_capacity_by_emirate.png")
    chart_mix(mix, MAPS / "gcc_capacity_mix.png")
    web_map(plants, em_summary, buffer, OUT / "gulf_power_plants_interactive.html")

    gpkg = OUT / "gulf_energy.gpkg"
    gpkg.unlink(missing_ok=True)
    plants.to_file(gpkg, layer="gcc_power_plants", driver="GPKG")
    em_summary.to_file(gpkg, layer="uae_emirates_capacity", driver="GPKG")
    buffer.to_file(gpkg, layer="abu_dhabi_100km_buffer", driver="GPKG")

    (TABLES / "data_quality.txt").write_text("\n".join(log) + "\n")
    print("\n".join(log))
    print("\nCapacity by country (MW):\n", mix.to_string())
    print("\nAbu Dhabi buffer analysis:\n", buffer_stats.to_string(index=False))
    print(f"\n✓ outputs written to {OUT.relative_to(ROOT)}/")


if __name__ == "__main__":
    main()
