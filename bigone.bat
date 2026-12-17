@echo off
setlocal enabledelayedexpansion
title BIGONE - chat multi-agents
cd /d "%~dp0"

echo.
echo  ============================================
echo   U N I V E R S A L  -  Laurent Voanh
echo   Chat LLM multi-agents universel
echo  ============================================
echo.

where python >nul 2>nul
if errorlevel 1 (
    echo [BIGONE] Python introuvable. Installe Python depuis python.org
    echo             en cochant "Add Python to PATH", puis relance ce fichier.
    pause
    exit /b 1
)
rem Piege Windows : l'alias "python" du Microsoft Store existe dans le PATH
rem mais ne fait rien. On teste qu'il repond vraiment, sinon repli sur "py -3".
set "PYCMD=python"
python --version >nul 2>nul
if not errorlevel 1 goto :pyok
where py >nul 2>nul
if errorlevel 1 (
    echo [BIGONE] Python est installe mais ne repond pas - alias Microsoft Store ?
    echo           Desactive l'alias ou installe Python depuis python.org
    echo           en cochant "Add Python to PATH", puis relance ce fichier.
    pause
    exit /b 1
)
set "PYCMD=py -3"
:pyok

if exist "app\main.py" goto :deps

echo [BIGONE] Fichiers absents : installation automatique depuis GitHub...
set "REPO=LaurentVoanhcool/bigone"
set "ZIP=bigone-repo.zip"

set "GOT="
echo [BIGONE] Essai de la branche main...
powershell -NoProfile -Command "try { Invoke-WebRequest -UseBasicParsing -Uri 'https://github.com/!REPO!/archive/refs/heads/main.zip' -OutFile '!ZIP!' } catch { exit 1 }" >nul 2>nul
if exist "!ZIP!" (
    if exist "_tmp" rmdir /s /q "_tmp"
    powershell -NoProfile -Command "Expand-Archive -Force -Path '!ZIP!' -DestinationPath '_tmp'" >nul 2>nul
    set "SRC="
    for /d %%D in ("_tmp\*") do set "SRC=%%D"
    if exist "!SRC!\app\main.py" set "GOT=1"
)
if not defined GOT (
    echo [BIGONE] Echec du telechargement. Verifie ta connexion internet
    echo             puis relance, ou telecharge le depot manuellement.
    if exist "_tmp" rmdir /s /q "_tmp"
    if exist "!ZIP!" del "!ZIP!"
    pause
    exit /b 1
)

echo [BIGONE] Installation des fichiers BIGONE a cote du lanceur...
robocopy "!SRC!" . /E /NFL /NDL /NJH /NJS /NP /XF bigone.bat >nul
if errorlevel 8 (
    echo [BIGONE] Erreur pendant la copie des fichiers.
    pause
    exit /b 1
)
if exist "_tmp" rmdir /s /q "_tmp"
if exist "!ZIP!" del "!ZIP!"
echo [BIGONE] Installation terminee.

:deps
if not exist ".venv" (
    echo [BIGONE] Creation de l'environnement virtuel...
    %PYCMD% -m venv .venv
    if errorlevel 1 (
        echo [BIGONE] Impossible de creer le venv.
        pause
        exit /b 1
    )
)

call .venv\Scripts\activate.bat

echo [BIGONE] Verification des dependances (TTS voix francaise incluse)...
python -m pip install --quiet --upgrade pip
python -m pip install --quiet -r requirements.txt
if errorlevel 1 (
    echo [BIGONE] Echec de l'installation des dependances. Verifie ta connexion.
    pause
    exit /b 1
)

echo [BIGONE] Voix TTS francaises disponibles au premier usage (edge-tts, fr-FR homme/femme).

echo [BIGONE] Verification de ffmpeg (pour exporter l'animation en MP4)...
where ffmpeg >nul 2>nul
if errorlevel 1 (
    if exist "ffmpeg\bin\ffmpeg.exe" (
        echo [BIGONE] ffmpeg local trouve.
        set "PATH=%CD%\ffmpeg\bin;%PATH%"
    ) else (
        echo [BIGONE] ffmpeg absent : installation automatique...
        winget install --id Gyan.FFmpeg -e --silent --accept-source-agreements --accept-package-agreements >nul 2>nul
        where ffmpeg >nul 2>nul
        if errorlevel 1 (
            echo [BIGONE] winget a echoue : telechargement d'une version statique...
            set "FFZIP=ffmpeg.zip"
            powershell -NoProfile -Command "try { [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12; Invoke-WebRequest -UseBasicParsing -Uri 'https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip' -OutFile '!FFZIP!' } catch { exit 1 }" >nul 2>nul
            if exist "!FFZIP!" (
                powershell -NoProfile -Command "Expand-Archive -Force -Path '!FFZIP!' -DestinationPath '_ff'" >nul 2>nul
                for /d %%D in ("_ff\ffmpeg*") do (
                    if not exist "ffmpeg" mkdir "ffmpeg"
                    robocopy "%%D\bin" "ffmpeg\bin" /E /NFL /NDL /NJH /NJS /NP >nul
                )
                if exist "_ff" rmdir /s /q "_ff"
                del "!FFZIP!" 2>nul
            )
            if exist "ffmpeg\bin\ffmpeg.exe" (
                echo [BIGONE] ffmpeg installe dans ffmpeg\bin.
                set "PATH=%CD%\ffmpeg\bin;%PATH%"
            ) else (
                echo [BIGONE] ffmpeg non installe : l'export MP4 sera indisponible,
                echo           mais l'animation reste utilisable dans le navigateur.
            )
        )
    )
) else (
    echo [BIGONE] ffmpeg trouve dans le PATH.
)

echo.
echo [BIGONE] Demarrage du serveur sur http://127.0.0.1:8603
echo             (laisse cette fenetre ouverte ; Ctrl+C pour arreter)
echo.
start "" http://127.0.0.1:8603
python -m app.main

pause
