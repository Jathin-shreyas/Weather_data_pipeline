# Indian Weather Data Pipeline

[![Test and deploy](https://github.com/Jathin-shreyas/Weather_data_pipeline/actions/workflows/deploy.yml/badge.svg)](https://github.com/Jathin-shreyas/Weather_data_pipeline/actions/workflows/deploy.yml)

A Databricks pipeline that loads hourly weather data for 10 Indian cities, cleans it and arranges it in a star schema for reporting. It loads only recent data on each run, and GitHub Actions tests and deploys it.

**Built with:** Python, PySpark, Delta Lake, SQL, Databricks (serverless), GitHub Actions

## How it works

```mermaid
flowchart LR
    API[Open-Meteo API] -->|only recent days| B[(Bronze<br/>raw JSON)]
    B --> S[(Silver<br/>one clean row per<br/>city per hour)]
    S --> Q{Quality<br/>checks}
    Q -->|pass| G[(Gold<br/>star schema)]
    Q -->|fail| X[Job stops]
```

| Step | What happens |
|---|---|
| **Extract** | Finds the latest date already loaded for each city and asks the API only for the days since then. Retries with longer waits if the API is busy or down. |
| **Bronze** | Saves the raw API response. Rows are only ever added. |
| **Silver** | Turns the JSON into rows, removes bad values and uses `MERGE` so a city and hour never appears twice. |
| **Checks** | Stops the job if there are duplicates or a city is missing. |
| **Gold** | Builds the star schema and a daily summary table. |

## Data model

```mermaid
erDiagram
    dim_city ||--o{ fact_weather_hourly : city_key
    dim_date ||--o{ fact_weather_hourly : date_key
    dim_city {
        bigint city_key
        string city
        string state
        double latitude
        double longitude
        double heat_alert_c
        timestamp valid_from
        timestamp valid_to
        boolean is_current
    }
    dim_date {
        int date_key
        date date
        int year
        int month
        string day_name
        boolean is_weekend
    }
    fact_weather_hourly {
        bigint city_key
        int date_key
        timestamp observed_at_ist
        double temperature_c
        double humidity_pct
        double wind_kmh
        boolean is_heat_alert
    }
```

`dim_city` is a **slowly changing dimension (Type 2)**. If a city's heat alert limit changes, the old row is closed and a new one is added, so old readings keep the limit that applied at the time. The limits are example settings for this project, not official ones.

`gold_daily_weather` holds one row per city per day.

## Results

| | Rows in the fact table | Duplicates |
|---|---|---|
| First run (30 days of history) | 7,430 | 0 |
| Second run, about an hour later | 7,440 | 0 |

The second run fetched the last two days again, but the table grew by only 10 rows: one new hour for each city.

## Design decisions

- **Why keep the raw JSON?** If the cleaning logic is wrong, the tables can be rebuilt without calling the API again.
- **Why fetch one extra day?** Recent readings can be corrected later. `MERGE` updates them safely.
- **Why drop future hours?** The API also returns a forecast for the rest of the day. This project keeps past hours only.
- **Why rebuild gold every run?** The data is small, so a full rebuild is simple and always matches silver. With much more data, I would update only the changed days.
- **Why one environment?** This is a personal project. In a team I would add dev and UAT, with an approval before prod.

## Testing and deployment

- **Pull request to `main`:** GitHub Actions runs the unit tests.
- **Merge to `main`:** the tests run again. If they pass, the job is deployed to Databricks from [`databricks.yml`](databricks.yml).

The daily schedule is in `databricks.yml` and is paused by default.

## Run it yourself

1. Create a free [Databricks Free Edition](https://docs.databricks.com/aws/en/getting-started/free-edition) account and fork this repo.
2. Add two repository secrets in GitHub: `DATABRICKS_HOST` (your workspace URL) and `DATABRICKS_TOKEN` (a personal access token).
3. Enable Actions on your fork, open **Test and deploy** and click **Run workflow**.
4. In Databricks, open **Jobs & Pipelines → weather_job** and click **Run now**.

To run the tests on your computer:

```bash
pip install -r requirements-dev.txt
python -m pytest -v
```

## Files

| File | Purpose |
|---|---|
| `weather_pipeline.ipynb` | The pipeline |
| `databricks.yml` | The Databricks job, defined as code |
| `.github/workflows/deploy.yml` | Tests and deployment |
| `tests/` | Unit tests |
| `etl_script.py` | The first version: one city saved to a CSV file |

## Data source

Weather data by [Open-Meteo.com](https://open-meteo.com/), licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
