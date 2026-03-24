# Fails with exit code 1 if no SQL Server ODBC driver is registered (pre-flight for end users).
$drivers = Get-OdbcDriver -ErrorAction SilentlyContinue | Where-Object { $_.Name -match "ODBC Driver .* for SQL Server" }
if (-not $drivers) {
    Write-Error "No 'ODBC Driver xx for SQL Server' found. Install Microsoft ODBC Driver for SQL Server, or try: winget install Microsoft.SQLServer.ODBCDriver.18"
    exit 1
}
Write-Host "Found ODBC driver(s): $($drivers.Name -join ', ')"
exit 0
