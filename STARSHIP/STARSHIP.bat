@echo off
setlocal
title STARSHIP - comite multi-agents et film cinematique
cd /d "%~dp0"

echo.
echo  ============================================
echo   STARSHIP - comite multi-agents en direct
echo   installation et lancement (Windows 10/11)
echo   Tout s'installe DANS CE DOSSIER : %~dp0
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

REM ---- Installation DIRECTEMENT dans le dossier du .BAT ----
REM Le code (server\, web\), l'environnement (.venv\), tes images (media\)
REM et tes cles (cles.json) vivent tous ici, a cote du .bat.
echo [*] Dossier d'installation : %CD%

echo [*] Telechargement de la derniere version depuis GitHub...
curl -L -sS -o bigone.zip https://github.com/LaurentVoanhcool/bigone/archive/refs/heads/main.zip
if errorlevel 1 goto :horsligne

echo [*] Extraction...
if exist "bigone-main" rmdir /s /q "bigone-main"
tar -xf bigone.zip 2>nul
if not exist "bigone-main\STARSHIP\server\main.py" (
  echo [!] Archive incomplete : nouvel essai de telechargement...
  curl -L -sS -o bigone.zip https://github.com/LaurentVoanhcool/bigone/archive/refs/heads/main.zip
  if exist "bigone-main" rmdir /s /q "bigone-main"
  tar -xf bigone.zip 2>nul
)
if not exist "bigone-main\STARSHIP\server\main.py" goto :horsligne

REM ---- Mise a jour du code SANS toucher a .venv, media et cles.json ----
echo [*] Mise a jour du code (ton venv, tes images et tes cles sont conserves)...
xcopy /e /i /y "bigone-main\STARSHIP\server" "server" >nul
xcopy /e /i /y "bigone-main\STARSHIP\web" "web" >nul
copy /y "bigone-main\STARSHIP\requirements.txt" "requirements.txt" >nul
if exist "bigone-main\STARSHIP\cles.exemple.json" copy /y "bigone-main\STARSHIP\cles.exemple.json" "cles.exemple.json" >nul
if exist "bigone-main\STARSHIP\README.md" copy /y "bigone-main\STARSHIP\README.md" "README.md" >nul
rmdir /s /q "bigone-main"
del /q bigone.zip >nul 2>nul
goto :venv

:horsligne
if exist "server\main.py" (
  echo [!] Pas d'Internet ou archive indisponible : relance avec la version deja installee.
  goto :venv
)
echo [X] Telechargement impossible et aucune installation existante : verifie ta connexion.
pause & exit /b 1

:venv
if not exist "server\main.py" (
  echo [X] server\main.py absent de ce dossier : relance avec Internet.
  pause & exit /b 1
)
echo [*] Environnement Python isole (.venv dans ce dossier)...
if not exist ".venv" python -m venv .venv
".venv\Scripts\python.exe" -m pip install --upgrade pip --quiet
echo [*] Verification des dependances (FastAPI, uvicorn, httpx)...
".venv\Scripts\python.exe" -m pip install -r requirements.txt --quiet
if errorlevel 1 (
  ".venv\Scripts\python.exe" -c "import fastapi, uvicorn, httpx" >nul 2>nul
  if errorlevel 1 (
    echo [X] Echec de l'installation des dependances.
    pause & exit /b 1
  )
  echo [!] Dependances deja presentes : on continue hors ligne.
)

REM ---- Cles API : colle-les directement dans le HUD (champ "Cles API",
REM bouton ARMER LA FLOTTE) - armement a chaud + sauvegarde auto dans
REM PROFILE\STARTRECK\cles.json. Ou remplis cles.json ici.

echo.
echo  ============================================
echo   STARSHIP pret : http://127.0.0.1:7891
echo   Installation : %CD%
echo   Ferme cette fenetre pour arreter.
echo  ============================================
echo.
start "" cmd /c "timeout /t 3 >nul & start http://127.0.0.1:7891"
".venv\Scripts\python.exe" -m uvicorn server.main:app --host 127.0.0.1 --port 7891
pause
