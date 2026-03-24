# SEAO Desktop Ingestion Manager

Windows desktop app: validate SEAO JSON, duplicate checks, import into SQL Server.

**Needs:** Python 3.11+, [ODBC Driver for SQL Server](https://learn.microsoft.com/sql/connect/odbc/download-odbc-driver-for-sql-server), network to your server.

```bash
pip install -r requirements.txt
python -m app.main
```

(Optional: `pip install -e .` then `seao-ingest`.) Profiles: `%LOCALAPPDATA%\SEAOIngestion\`. Log file: `%LOCALAPPDATA%\SEAOIngestion\logs\seao_ingestion.log` (useful when running the frozen `.exe` with no console). Tests: `pytest`.

**Windows .exe:** run `installer/windows/build_exe.ps1`, then use only `dist\SEAOIngestion\SEAOIngestion.exe` plus its `_internal` folder (zip that whole folder). Do not run the exe under `build\`.

