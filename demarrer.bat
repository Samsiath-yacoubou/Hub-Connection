@echo off
cd /d "%~dp0"
title Plateforme PF - demarrage
echo.
echo   Plateforme PF : demarrage
echo   =========================
echo.

rem 1. Base de donnees (service Windows, normalement deja lance au demarrage du PC)
sc query postgresql-x64-18 | find "RUNNING" >nul
if errorlevel 1 (
  echo   [!] PostgreSQL est arrete : tentative de demarrage...
  net start postgresql-x64-18 >nul 2>&1
  sc query postgresql-x64-18 | find "RUNNING" >nul
  if errorlevel 1 (
    echo   [X] Impossible de demarrer PostgreSQL. Clic droit sur ce fichier : "Executer en tant qu'administrateur".
    pause
    exit /b 1
  )
)
echo   [OK] Base de donnees PostgreSQL

rem 2. Le hub (port 8000)
netstat -ano | find "127.0.0.1:8000 " | find "LISTENING" >nul
if errorlevel 1 (
  start "Hub - ne pas fermer" /min cmd /k ".venv\Scripts\python.exe -m uvicorn app.main:app --port 8000"
  echo   [OK] Hub lance dans sa propre fenetre
) else (
  echo   [OK] Hub deja lance
)

rem 3. L'interface (port 5173)
netstat -ano | find ":5173 " | find "LISTENING" >nul
if errorlevel 1 (
  start "Interface - ne pas fermer" /min cmd /k "cd frontend && npm run dev"
  echo   [OK] Interface lancee dans sa propre fenetre
) else (
  echo   [OK] Interface deja lancee
)

rem 4. Attendre que le hub reponde, puis ouvrir le navigateur
echo.
echo   Attente du hub...
for /l %%i in (1,1,40) do (
  curl -s -m 2 http://127.0.0.1:8000/sante | find "ok" >nul && goto pret
  ping -n 2 127.0.0.1 >nul
)
echo   [X] Le hub ne repond pas. Regardez la fenetre "Hub - ne pas fermer" pour voir l'erreur.
pause
exit /b 1

:pret
ping -n 3 127.0.0.1 >nul
start "" http://localhost:5173
echo   [OK] Plateforme prete : http://localhost:5173
echo.
echo   Pour tout arreter : fermez les fenetres "Hub" et "Interface".
ping -n 6 127.0.0.1 >nul
