param([int]$Port = 8000, [string]$Python = 'python')
$ErrorActionPreference = 'Stop'
Push-Location $PSScriptRoot
try {
    $env:VITE_USE_BACKEND = 'true'
    $env:VITE_WHATSAPP_PILOT = 'true'
    $env:VITE_API_BASE_URL = '/api/v1'
    New-Item -ItemType Directory -Path backend/.venv -Force | Out-Null
    npm.cmd run build -- --outDir backend/.venv/notifications-demo
    if ($LASTEXITCODE) { throw 'Falló la compilación del portal.' }

    Push-Location backend
    try {
        $env:DATABASE_URL = "sqlite:///./.venv/demo-$([guid]::NewGuid().ToString('N')).db"
        $env:WHATSAPP_PILOT_ENABLED = 'true'
        $env:WHATSAPP_MODE = 'simulation'
        $env:ACADEMIC_EMAIL_ENABLED = 'true'
        $env:ACADEMIC_EMAIL_MODE = 'simulation'
        $env:APP_ORIGIN = "http://127.0.0.1:$Port"
        $env:COOKIE_SECURE = 'false'
        & $Python -m alembic upgrade head
        if ($LASTEXITCODE) { throw 'Falló la migración de la base de prueba.' }
        & $Python -c 'from app.db import database_engine; from app.seed_whatsapp_pilot import seed; from sqlalchemy.orm import Session; session = Session(database_engine()); seed(session, "Solo-Demo-2026!", academic_demo=True); session.commit(); session.close()'
        if ($LASTEXITCODE) { throw 'Falló la carga de cuentas ficticias.' }
        Write-Host "Portal: $env:APP_ORIGIN"
        Write-Host 'Administración: coordinacion-wa@example.com · Clave de prueba: Solo-Demo-2026!'
        & $Python -c 'import sys, uvicorn; from fastapi.staticfiles import StaticFiles; from app.main import app; app.mount("/", StaticFiles(directory=".venv/notifications-demo", html=True)); uvicorn.run(app, host="127.0.0.1", port=int(sys.argv[1]))' $Port
        if ($LASTEXITCODE) { throw 'Falló el servidor de prueba.' }
    } finally {
        Pop-Location
    }
} finally {
    Pop-Location
}
