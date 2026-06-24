# RAG Knowledge Platform - Local Development Startup Script
# Infrastructure runs in Docker, FastAPI + Celery run locally on Windows

Write-Host "==========================================" -ForegroundColor Cyan
Write-Host "RAG Knowledge Platform - Local Startup" -ForegroundColor Cyan
Write-Host "==========================================" -ForegroundColor Cyan
Write-Host ""

# Step 1: Start infrastructure services in Docker
Write-Host "Step 1: Starting infrastructure services (Docker)..." -ForegroundColor Yellow
Write-Host "  - PostgreSQL (port 5432)" -ForegroundColor Gray
Write-Host "  - Qdrant (port 6333)" -ForegroundColor Gray
Write-Host "  - Redis (port 6379)" -ForegroundColor Gray
Write-Host ""

docker-compose up -d

if ($LASTEXITCODE -ne 0) {
    Write-Error "Failed to start Docker services. Make sure Docker is running."
    exit 1
}

# Wait for services to be ready
Write-Host "Waiting for services to be ready..." -ForegroundColor Yellow
Start-Sleep -Seconds 5

# Check PostgreSQL
$pgReady = $false
$retries = 0
while (-not $pgReady -and $retries -lt 10) {
    try {
        $conn = New-Object System.Data.Odbc.OdbcConnection
        $conn.ConnectionString = "Driver={PostgreSQL UNICODE};Server=localhost;Port=5432;Database=ragdb;Uid=postgres;Pwd=postgres;"
        $conn.Open()
        $conn.Close()
        $pgReady = $true
    } catch {
        $retries++
        Write-Host "  PostgreSQL not ready yet... ($retries/10)" -ForegroundColor Gray
        Start-Sleep -Seconds 2
    }
}

if (-not $pgReady) {
    Write-Warning "PostgreSQL may not be fully ready yet. Continuing anyway..."
}

Write-Host ""
Write-Host "Infrastructure services started!" -ForegroundColor Green
Write-Host ""

# Step 2: Check Python dependencies
Write-Host "Step 2: Checking Python dependencies..." -ForegroundColor Yellow

$requiredPackages = @(
    "fastapi",
    "uvicorn",
    "sqlalchemy",
    "asyncpg",
    "qdrant-client",
    "redis",
    "celery",
    "sentence-transformers",
    "pydantic",
    "pydantic-settings",
    "httpx",
    "structlog",
    "pypdf",
    "python-docx",
    "aiofiles"
)

$missingPackages = @()
foreach ($pkg in $requiredPackages) {
    $result = python -c "import $pkg" 2>&1
    if ($LASTEXITCODE -ne 0) {
        $missingPackages += $pkg
    }
}

if ($missingPackages.Count -gt 0) {
    Write-Host "Missing packages: $($missingPackages -join ', ')" -ForegroundColor Red
    Write-Host "Installing missing packages..." -ForegroundColor Yellow
    pip install $missingPackages
}

Write-Host "All Python dependencies ready!" -ForegroundColor Green
Write-Host ""

# Step 3: Start Celery Worker in background
Write-Host "Step 3: Starting Celery worker..." -ForegroundColor Yellow
$celeryJob = Start-Job -ScriptBlock {
    Set-Location $using:PWD
    celery -A app.celery_app worker --loglevel=info --concurrency=2 -P solo
}
Write-Host "Celery worker started in background (Job ID: $($celeryJob.Id))" -ForegroundColor Green
Write-Host ""

# Step 4: Start FastAPI application
Write-Host "Step 4: Starting FastAPI application..." -ForegroundColor Yellow
Write-Host "  API will be available at: http://localhost:8000" -ForegroundColor Cyan
Write-Host "  API docs at: http://localhost:8000/docs" -ForegroundColor Cyan
Write-Host ""
Write-Host "Press Ctrl+C to stop all services" -ForegroundColor Magenta
Write-Host ""

try {
    uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
} finally {
    # Cleanup: Stop Celery worker
    Write-Host ""
    Write-Host "Stopping Celery worker..." -ForegroundColor Yellow
    Stop-Job $celeryJob
    Remove-Job $celeryJob

    # Stop Docker services
    Write-Host "Stopping Docker services..." -ForegroundColor Yellow
    docker-compose down

    Write-Host ""
    Write-Host "All services stopped." -ForegroundColor Green
}
