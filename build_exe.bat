@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
rem Python 3.8 ile derlenen EXE Windows 7/8/10/11'de calisir.
rem Daha yeni Python ile derlenirse Windows 7 ve 8'de ACILMAZ.
set PY=py -3.8
%PY% --version >nul 2>&1 || (
  echo Python 3.8 bulunamadi, kurulu Python ile devam ediliyor. EXE sadece Windows 10/11'de calisabilir.
  set PY=py -3
)
%PY% --version >nul 2>&1 || set PY=python
%PY% -m venv .derleme || goto hata
call .derleme\Scripts\activate.bat
python -m pip install --upgrade pip
python -c "import sys; sys.exit(sys.version_info[:2]!=(3,8))" && (
  python -m pip install "pyinstaller==5.13.2" || goto hata
) || (
  python -m pip install pyinstaller || goto hata
)
for /f %%a in ('python -c "import struct;print(struct.calcsize('P')*8)"') do set BIT=%%a
python -m PyInstaller --noconfirm --clean --onefile --windowed --icon varlik\nonespec.ico --version-file surum.txt --add-data "varlik;varlik" --name NoneSpec_%BIT%bit nonespec.py || goto hata
echo.
echo Tamam: dist\NoneSpec_%BIT%bit.exe
pause
exit /b 0
:hata
echo.
echo Derleme basarisiz. Yukaridaki hata satirina bakin.
pause
exit /b 1
