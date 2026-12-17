@echo off
setlocal enabledelayedexpansion
title UNIVERSAL - chat multi-agents
cd /d "%~dp0"

echo.
echo  ============================================
echo   U N I V E R S A L  -  Laurent Voanh
echo   Chat LLM multi-agents universel
echo  ============================================
echo.

where python >nul 2>nul
if errorlevel 1 (
    echo [UNIVERSAL] Python introuvable. Installe Python depuis python.org
    echo             en cochant "Add Python to PATH", puis relance ce fichier.
    pause
    exit /b 1
)

if exist "app\main.py" goto :deps

echo [UNIVERSAL] Fichiers absents : installation automatique depuis GitHub...
set "REPO=LaurentVoanhcool/lsocioV2"
set "ZIP=universal-repo.zip"

set "GOT="
echo [UNIVERSAL] Essai de la branche main...
powershell -NoProfile -Command "try { Invoke-WebRequest -UseBasicParsing -Uri 'https://github.com/!REPO!/archive/refs/heads/main.zip' -OutFile '!ZIP!' } catch { exit 1 }" >nul 2>nul
if exist "!ZIP!" (
    if exist "_tmp" rmdir /s /q "_tmp"
    powershell -NoProfile -Command "Expand-Archive -Force -Path '!ZIP!' -DestinationPath '_tmp'" >nul 2>nul
    set "SRC="
    for /d %%D in ("_tmp\*") do set "SRC=%%D"
    if exist "!SRC!\universal\app\main.py" set "GOT=1"
)
if not defined GOT (
    echo [UNIVERSAL] Echec du telechargement. Verifie ta connexion internet
    echo             puis relance, ou telecharge le dossier universal manuellement.
    if exist "_tmp" rmdir /s /q "_tmp"
    if exist "!ZIP!" del "!ZIP!"
    pause
    exit /b 1
)

echo [UNIVERSAL] Installation des fichiers UNIVERSAL a cote du lanceur...
robocopy "!SRC!\universal" . /E /NFL /NDL /NJH /NJS /NP /XF universal.bat >nul
if errorlevel 8 (
    echo [UNIVERSAL] Erreur pendant la copie des fichiers.
    pause
    exit /b 1
)
if exist "_tmp" rmdir /s /q "_tmp"
if exist "!ZIP!" del "!ZIP!"
echo [UNIVERSAL] Installation terminee.

:deps
if not exist ".venv" (
    echo [UNIVERSAL] Creation de l'environnement virtuel...
    python -m venv .venv
    if errorlevel 1 (
        echo [UNIVERSAL] Impossible de creer le venv.
        pause
        exit /b 1
    )
)

call .venv\Scripts\activate.bat

echo [UNIVERSAL] Verification des dependances (TTS voix francaise incluse)...
python -m pip install --quiet --upgrade pip
python -m pip install --quiet -r requirements.txt
if errorlevel 1 (
    echo [UNIVERSAL] Echec de l'installation des dependances. Verifie ta connexion.
    pause
    exit /b 1
)

echo [UNIVERSAL] Voix TTS francaises disponibles au premier usage (edge-tts, fr-FR homme/femme).

echo.
echo [UNIVERSAL] Demarrage du serveur sur http://127.0.0.1:8602
echo             (laisse cette fenetre ouverte ; Ctrl+C pour arreter)
echo.
start "" http://127.0.0.1:8602
python -m app.main

pause
