# Launch Iveraxis backend, scan worker, and Next.js frontend
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$Backend = Join-Path $Root "backend"
$Py = Join-Path $Backend ".venv\Scripts\python.exe"

if (-not (Test-Path $Py)) {
    Write-Error "Python venv not found at $Py. Run: cd backend; python -m venv .venv; .\.venv\Scripts\pip install -r requirements.txt"
}

Write-Host "Applying database migrations..."
Push-Location $Backend
& $Py -m alembic upgrade head
Pop-Location

Write-Host "Starting FastAPI backend (http://127.0.0.1:8000)..."
$apiProc = Start-Process -FilePath $Py -ArgumentList "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000" -WorkingDirectory $Backend -PassThru

Write-Host "Starting scan worker..."
$workerProc = Start-Process -FilePath $Py -ArgumentList "-m", "scanner.worker" -WorkingDirectory $Backend -PassThru

Write-Host "Starting Next.js frontend (http://localhost:3000)..."
Push-Location $Root
try {
    if (Test-Path (Join-Path $Root ".next\BUILD_ID")) {
        npm.cmd run start
    } else {
        npm.cmd run dev
    }
} finally {
    Pop-Location
    Stop-Process -Id $apiProc.Id -Force -ErrorAction SilentlyContinue
    Stop-Process -Id $workerProc.Id -Force -ErrorAction SilentlyContinue
}
