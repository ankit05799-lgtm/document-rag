# Pre-download Sentence Transformers Model
# Run this script on your Windows machine before building Docker
# This downloads the model to your local HuggingFace cache, which is then mounted into Docker

Write-Host "==========================================" -ForegroundColor Cyan
Write-Host "Pre-downloading Embedding Model" -ForegroundColor Cyan
Write-Host "==========================================" -ForegroundColor Cyan
Write-Host ""
Write-Host "This script will download the sentence-transformers model to your local cache." -ForegroundColor Yellow
Write-Host "The Docker container will mount this cache as a read-only volume." -ForegroundColor Yellow
Write-Host ""

# Check if Python is available
$pythonCmd = Get-Command python -ErrorAction SilentlyContinue
if (-not $pythonCmd) {
    $pythonCmd = Get-Command python3 -ErrorAction SilentlyContinue
}

if (-not $pythonCmd) {
    Write-Error "Python not found! Please install Python first."
    exit 1
}

Write-Host "Using Python: $($pythonCmd.Source)" -ForegroundColor Green

# Create a temporary Python script to download the model
$tempScript = [System.IO.Path]::GetTempFileName() + ".py"

$scriptContent = @"
import os
from sentence_transformers import SentenceTransformer

model_name = "sentence-transformers/all-MiniLM-L6-v2"
cache_dir = os.path.expanduser("~/.cache/huggingface")

print(f"Downloading model: {model_name}")
print(f"Cache directory: {cache_dir}")
print("This may take a few minutes...")

# Download the model
model = SentenceTransformer(model_name)

# Test it works
embedding = model.encode("Test sentence")
print(f"Model loaded successfully! Vector size: {len(embedding)}")
print(f"Model cached at: {cache_dir}")
"@

Set-Content -Path $tempScript -Value $scriptContent

# Run the Python script
Write-Host ""
Write-Host "Downloading model (this may take 5-10 minutes)..." -ForegroundColor Yellow
& $pythonCmd.Source $tempScript

# Clean up
Remove-Item $tempScript -ErrorAction SilentlyContinue

Write-Host ""
Write-Host "==========================================" -ForegroundColor Green
Write-Host "Model download complete!" -ForegroundColor Green
Write-Host "==========================================" -ForegroundColor Green
Write-Host ""
Write-Host "The model is now cached at: ~/.cache/huggingface" -ForegroundColor Cyan
Write-Host "Docker will mount this directory as a read-only volume." -ForegroundColor Cyan
Write-Host ""
Write-Host "Next steps:" -ForegroundColor White
Write-Host "  1. Build Docker: docker-compose build" -ForegroundColor White
Write-Host "  2. Start services: docker-compose up -d" -ForegroundColor White
