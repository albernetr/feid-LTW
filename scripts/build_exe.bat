@echo off
cd /d "%~dp0.."
call .venv\Scripts\activate.bat || (echo Ejecuta primero scripts\install.bat & exit /b 1)
pip install -r requirements-dev.txt || exit /b 1
if exist dist\LocalTestWorkspace rmdir /s /q dist\LocalTestWorkspace
if exist build rmdir /s /q build
rem src\ en el path para que PyInstaller incluya feid_quality
set "PYTHONPATH=%CD%\src;%PYTHONPATH%"
nicegui-pack --onedir --name LocalTestWorkspace --add-data "src\feid_quality\platform\persistence\migrations;feid_quality\platform\persistence\migrations" --add-data "src\feid_quality\entrypoints\web\static;feid_quality\entrypoints\web\static" run.py || exit /b 1
echo Ejecutable en dist\LocalTestWorkspace\LocalTestWorkspace.exe  (puerto con LTW_PORT, scheduler con --scheduler)
echo Chromium no se incluye: ejecuta "python -m playwright install chromium" en el equipo destino para casos UI.
echo Nota: ruta de compilacion corta (p. ej. C:\build) evita errores de rutas largas de Windows.
