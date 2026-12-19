"""Download the open datasets used in this project into data/raw/.

Sources
-------
- WRI Global Power Plant Database v1.3.0 (CC BY 4.0)
  https://github.com/wri/global-power-plant-database
- Natural Earth 1:10m Admin 0 (countries) and Admin 1 (states/emirates), public domain
  https://www.naturalearthdata.com/ (GeoJSON mirror: github.com/nvkelso/natural-earth-vector)

Usage:  python src/download_data.py
"""
from pathlib import Path
from urllib.request import urlretrieve

RAW = Path(__file__).resolve().parents[1] / "data" / "raw"

SOURCES = {
    "global_power_plant_database.csv":
        "https://raw.githubusercontent.com/wri/global-power-plant-database/master/"
        "output_database/global_power_plant_database.csv",
    "ne_10m_admin_0_countries.geojson":
        "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/"
        "geojson/ne_10m_admin_0_countries.geojson",
    "ne_10m_admin_1_states_provinces.geojson":
        "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/"
        "geojson/ne_10m_admin_1_states_provinces.geojson",
}


def main() -> None:
    RAW.mkdir(parents=True, exist_ok=True)
    for name, url in SOURCES.items():
        target = RAW / name
        if target.exists():
            print(f"✓ {name} already downloaded")
            continue
        print(f"↓ downloading {name} ...")
        urlretrieve(url, target)
        print(f"✓ saved {target.relative_to(RAW.parents[1])} ({target.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
