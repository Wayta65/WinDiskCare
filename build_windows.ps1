$ErrorActionPreference = 'Stop'
python --version
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
$env:PYTHONPATH = 'src'
python -m compileall -q src tests
if ($LASTEXITCODE -ne 0) { throw 'Compile check failed.' }
python -m unittest discover -s tests -v
if ($LASTEXITCODE -ne 0) { throw 'Tests failed; packaging cancelled.' }
python -m PyInstaller --noconfirm --clean --windowed --name WinDiskCare --paths src src/run.py
if ($LASTEXITCODE -ne 0) { throw 'PyInstaller failed.' }
if (-not (Test-Path 'dist/WinDiskCare/WinDiskCare.exe')) { throw 'EXE not found.' }
Write-Host 'Build complete: dist/WinDiskCare/WinDiskCare.exe'
