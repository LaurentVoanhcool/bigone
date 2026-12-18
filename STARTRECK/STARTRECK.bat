@echo off
setlocal
title STARTRECK - installation et lancement
echo.
echo  ============================================
echo   STARTRECK - comite multi-agents en direct
echo   installation automatique (Windows 10/11)
echo  ============================================
echo.

where curl >nul 2>nul
if errorlevel 1 (
  echo [X] curl.exe introuvable : fourni avec Windows 10 1803+. Mets a jour Windows ou installe curl.
  pause & exit /b 1
)
where tar >nul 2>nul
if errorlevel 1 (
  echo [X] tar.exe introuvable : fourni avec Windows 10 1803+.
  pause & exit /b 1
)
where python >nul 2>nul
if errorlevel 1 (
  echo [X] Python introuvable. Installe Python 3.10+ depuis https://www.python.org/downloads/
  echo     et coche "Add python.exe to PATH" pendant l'installation.
  pause & exit /b 1
)

REM ---- Installation DANS LE DOSSIER DU .BAT (sous-dossier STARTRECK) ----
set "DEST=%~dp0STARTRECK"
echo [*] Destination : %DEST%
if not exist "%DEST%" mkdir "%DEST%"
cd /d "%DEST%"
echo [*] Telechargement de STARTRECK depuis GitHub...
curl -L -sS -o bigone.zip https://github.com/LaurentVoanhcool/bigone/archive/refs/heads/main.zip
if errorlevel 1 (
  echo [X] Telechargement impossible : verifie ta connexion Internet.
  pause & exit /b 1
)
echo [*] Extraction...
if exist "bigone-main" rmdir /s /q "bigone-main"
tar -xf bigone.zip
if errorlevel 1 (
  echo [X] Extraction impossible.
  pause & exit /b 1
)
if exist "bigone-main\STARTRECK" (cd "bigone-main\STARTRECK") else (cd STARTRECK 2>nul)
if not exist "server\main.py" (
  echo [X] Dossier STARTRECK introuvable dans l'archive.
  pause & exit /b 1
)

echo [*] Environnement Python isole...
if not exist ".venv" python -m venv .venv
".venv\Scripts\python.exe" -m pip install --upgrade pip --quiet
echo [*] Installation des dependances (FastAPI, uvicorn, httpx)...
".venv\Scripts\python.exe" -m pip install -r requirements.txt --quiet
if errorlevel 1 (
  echo [X] Echec de l'installation des dependances.
  pause & exit /b 1
)

REM ---- Cles API (optionnel) : format "label|rpm|cle", separees par des virgules
REM set STARTRECK_API_KEYS=cle-1|60|sk-xxxx,cle-2|120|sk-yyyy
REM Sans cle : STARTRECK refuse de lancer une mission et te dit quoi remplir.
REM Le plus simple : colle tes cles DIRECTEMENT dans le HUD (champ "Cles API",
REM bouton ARMER LA FLOTTE) - armement a chaud + sauvegarde auto dans cles.json.

echo.
echo  ============================================
echo   STARTRECK pret : http://127.0.0.1:7890
echo   Installation : %DEST%
echo   Ferme cette fenetre pour arreter.
echo  ============================================
echo.
start "" cmd /c "timeout /t 3 >nul & start http://127.0.0.1:7890"
".venv\Scripts\python.exe" -m uvicorn server.main:app --host 127.0.0.1 --port 7890
pause
