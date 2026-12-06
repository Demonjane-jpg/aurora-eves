# Launch AuroraEves in Windows using the virtual environment
$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$PythonW = Join-Path $ProjectRoot ".venv\Scripts\pythonw.exe"
$PythonExe = Join-Path $ProjectRoot ".venv\Scripts\python.exe"

if (Test-Path $PythonW) {
    Start-Process -FilePath $PythonW -ArgumentList @("-m", "aurora_eves", "--settings") -WorkingDirectory $ProjectRoot
} elseif (Test-Path $PythonExe) {
    Start-Process -FilePath $PythonExe -ArgumentList @("-m", "aurora_eves", "--settings") -WorkingDirectory $ProjectRoot
} else {
    Write-Error "Virtual environment not found at $ProjectRoot\.venv. Run 'uv venv --python 3.12 .venv' and install dependencies first."
}
