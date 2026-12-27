# One-time setup for ETHOS AI. The only step that uses the internet.
# Run:  powershell -ExecutionPolicy Bypass -File setup.ps1
# Safe to run again: finished downloads are checked and skipped.
param([string]$Python = "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe")
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
Set-Location $PSScriptRoot

$Data = if ($env:ETHOS_DATA_DIR) { $env:ETHOS_DATA_DIR } else { "$env:USERPROFILE\ethos-ai-data" }
$LlamaBuild = "b13368"
$QwenCommit = "91cad51170dc346986eccefdc2dd33a9da36ead9"

function Assert-Success($what) { if ($LASTEXITCODE -ne 0) { throw "$what failed (exit code $LASTEXITCODE)" } }

function Test-Hash($path, $sha256) {
    (Test-Path $path) -and ((Get-FileHash $path -Algorithm SHA256).Hash -eq $sha256)
}

# Download to a .part file, continue it if interrupted, and keep it only if the hash is right.
function Get-Verified($url, $path, $sha256) {
    if (Test-Hash $path $sha256) { "  already here: $(Split-Path $path -Leaf)"; return }
    "  downloading $(Split-Path $path -Leaf)"
    curl.exe -L -sS --fail --retry 8 --retry-all-errors -C - -o "$path.part" $url
    Assert-Success "Download of $url"
    if (-not (Test-Hash "$path.part" $sha256)) {
        Remove-Item "$path.part"
        throw "Wrong SHA-256 for $url. The file changed or was damaged, so it was deleted."
    }
    Move-Item -Force "$path.part" $path
}

"1/6 Folders in $Data"
foreach ($name in "models", "pdf", "index", "db", "llama.cpp") { New-Item -ItemType Directory -Force "$Data\$name" | Out-Null }

"2/6 Python packages"
if (-not (Test-Path $Python)) { throw "Python 3.12 not found at $Python. Pass its path with -Python." }
$VenvPython = "$Data\venv\Scripts\python.exe"
if (-not (Test-Path $VenvPython)) { & $Python -m venv "$Data\venv"; Assert-Success "Creating the virtual environment" }
& $VenvPython -m pip install --disable-pip-version-check -q -r requirements.txt -c constraints.txt
Assert-Success "Installing packages"

"3/6 Document"
Get-Verified "https://www.niti.gov.in/sites/default/files/2021-02/Responsible-AI-22022021.pdf" `
    "$Data\pdf\responsible-ai.pdf" "381272dfa3b7a098a98df31adad95a32b3b7d182eb1ef8b21ec4873ae9c70254"

"4/6 llama.cpp $LlamaBuild (CPU build)"
if (-not (Test-Path "$Data\llama.cpp\$LlamaBuild\llama-server.exe")) {
    $zip = "$Data\llama-$LlamaBuild.zip"
    Get-Verified "https://github.com/ggml-org/llama.cpp/releases/download/$LlamaBuild/llama-$LlamaBuild-bin-win-cpu-x64.zip" `
        $zip "6ddc1b22f4d41c191097cb1474e6ccc64d76f006c2b178cb04c61e64cddc103f"
    Expand-Archive -Force $zip "$Data\llama.cpp\$LlamaBuild"
    Remove-Item $zip
} else { "  already here" }

"5/6 Language model, about 1.1 GB"
Get-Verified "https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/resolve/$QwenCommit/qwen2.5-1.5b-instruct-q4_k_m.gguf" `
    "$Data\models\qwen2.5-1.5b-instruct-q4_k_m.gguf" "6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e"

"6/6 Search index (downloads the embedding model the first time)"
$env:HF_HUB_DISABLE_SYMLINKS_WARNING = "1"
$report = & $VenvPython ingest.py
Assert-Success "ingest.py"
"  $($report[0])"
& $VenvPython build_index.py
Assert-Success "build_index.py"
$onnx = Get-ChildItem "$Data\models" -Recurse -Filter "model_optimized.onnx" | Select-Object -First 1
if (-not (Test-Hash $onnx.FullName "51f1bd0addd6e859e42c2c8021a5e5461385bb676a649f4b269aa445449f2431")) { throw "The embedding model is not the pinned version." }

""
"Setup complete. Start the app with:"
"  & `"$VenvPython`" app.py"
