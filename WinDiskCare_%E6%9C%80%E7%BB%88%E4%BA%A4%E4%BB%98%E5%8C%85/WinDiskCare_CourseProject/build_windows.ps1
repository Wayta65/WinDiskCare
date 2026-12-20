$ErrorActionPreference = 'Stop'
python -m pip install --upgrade pip pyinstaller
$env:PYTHONPATH = 'src'
python -m unittest discover -s tests -v
pyinstaller --noconfirm --clean --windowed --name WinDiskCare --paths src src/run.py
Write-Host 'Build complete: dist/WinDiskCare/WinDiskCare.exe'
