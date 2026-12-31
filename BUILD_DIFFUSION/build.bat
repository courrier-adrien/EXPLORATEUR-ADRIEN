@echo off
rem Build de diffusion. Changer d abord VERSION dans ..\explorateur.py.
cd /d "%~dp0"
venv_build\Scripts\python.exe build.py
if errorlevel 1 echo ECHEC DE LA BUILD
pause
