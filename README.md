# Gulf Energy GIS — where the GCC's power capacity is, and from which fuels

A small, reproducible GIS analysis in Python of electricity generation infrastructure in the six GCC countries
(UAE, Saudi Arabia, Qatar, Kuwait, Bahrain, Oman), with a closer look at the UAE and Abu Dhabi.

![UAE installed capacity by emirate](outputs/maps/uae_capacity_by_emirate.png)

## Questions

1. Where is installed power capacity located across the GCC, and from which primary fuels?
2. How is the UAE's capacity distributed across the seven emirates?
3. How much of the UAE's capacity lies within 100 km of Abu Dhabi city?

## Data

| Dataset | Use | Licence |
|---|---|---|
| [WRI Global Power Plant Database v1.3.0](https://github.com/wri/global-power-plant-database) | plant locations, primary fuel, capacity (MW) | CC BY 4.0 |
| [Natural Earth 1:10m Admin 0 and Admin 1](https://www.naturalearthdata.com/) | country and emirate boundaries | public domain |

Raw files are downloaded by `src/download_data.py` (not committed). The cleaned GCC subset is committed in
`data/processed/gcc_power_plants.csv`.

## Method

- **Cleaning and checks** (logged in `outputs/tables/data_quality.txt`): duplicate plant IDs, missing coordinates,
  non-positive capacities, missing commissioning years, stray characters in plant names.
- **Projections**: distances and areas are computed in metres, in UTM zone 39N (GCC) and UTM zone 40N (UAE),
  never in degrees. Data are stored in WGS 84.
- **Spatial join**: each UAE plant is assigned to the emirate polygon that contains it (`geopandas.sjoin`).
  Coastal plants that fall just outside the generalised 1:10m coastline (13 of 30) are assigned to the nearest
  emirate (`sjoin_nearest`).
- **Buffer analysis**: a 100 km buffer around Abu Dhabi city, built in UTM 40N, selects the plants inside it.
- **Outputs**: static maps (Matplotlib, with scale bar and north arrow), an interactive web map (Folium/Leaflet),
  summary tables (CSV) and a GeoPackage that opens directly in **QGIS**.

## Results (data as recorded in the WRI database)

| Country | Gas (MW) | Oil (MW) | Solar (MW) | Total (MW) | Solar share |
|---|---:|---:|---:|---:|---:|
| Saudi Arabia | 34,502 | 49,702 | 137 | 84,342 | 0.2 % |
| United Arab Emirates | 29,487 | 0 | 840 | 30,327 | 2.8 % |
| Kuwait | 17,820 | 0 | 10 | 17,830 | 0.1 % |
| Qatar | 10,548 | 0 | 0 | 10,548 | 0.0 % |
| Bahrain | 7,574 | 7 | 5 | 7,586 | 0.1 % |
| Oman | 4,872 | 0 | 1,139 | 6,011 | 18.9 % |

- **UAE by emirate**: Abu Dhabi 14.3 GW (9 plants), Dubai 10.0 GW (13 plants, including 730 MW of solar),
  Fujairah 3.0 GW, Sharjah 2.2 GW, Ajman 0.8 GW. No plant is recorded in Ras Al Khaimah or Umm Al Quwain.
- **Buffer analysis**: 7 plants with 9.4 GW (31 % of recorded UAE capacity) lie within 100 km of Abu Dhabi city.
- Gas dominates everywhere; Saudi Arabia is the only country with a large oil-fired fleet.

![GCC power plants by fuel](outputs/maps/gcc_power_plants_by_fuel.png)
![Capacity mix](outputs/maps/gcc_capacity_mix.png)

## Limitations

- The WRI database is a snapshot (most capacity figures date from 2017–2019) and is no longer updated. Plants
  commissioned after that are missing. In the UAE, for example, the Barakah nuclear plant and the Noor Abu Dhabi
  and Al Dhafra solar parks are not in the data, so the real solar and low-carbon shares today are much higher.
  The results describe the database, not the current grid.
- Capacity is nameplate capacity, not generation; it says nothing about how much each plant runs.
- 33 of 161 GCC plants have no commissioning year; this does not affect the maps.
- Natural Earth boundaries are generalised (1:10m), which is why some coastal plants need nearest-emirate matching.

## Run it

```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python src/download_data.py      # ~65 MB of open data into data/raw/
python src/gulf_power_map.py     # writes everything to outputs/
```

Open `outputs/gulf_power_plants_interactive.html` in a browser, or `outputs/gulf_energy.gpkg` in QGIS
(layers: `gcc_power_plants`, `uae_emirates_capacity`, `abu_dhabi_100km_buffer`).

## Repository layout

```
src/download_data.py        downloads the open datasets
src/gulf_power_map.py       cleaning, spatial join, buffer analysis, maps, exports
data/processed/             cleaned GCC subset (CSV)
outputs/maps/               static maps (PNG)
outputs/tables/             summary tables and data-quality log
outputs/gulf_energy.gpkg    GeoPackage for QGIS
outputs/gulf_power_plants_interactive.html
```

## Author

Nadin ELSHAFEY — [LinkedIn](https://www.linkedin.com/in/nadin-elshafey/) · [GitHub](https://github.com/nadeenfarid)

Code: MIT licence. Data: see the licences above (WRI data © World Resources Institute, CC BY 4.0).
