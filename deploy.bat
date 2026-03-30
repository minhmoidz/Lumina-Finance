@echo off
REM ╔══════════════════════════════════════════════════════════════╗
REM ║  LUMINA FINANCE — One-click Deploy (Windows)               ║
REM ║  Usage: deploy.bat                                          ║
REM ╚══════════════════════════════════════════════════════════════╝

echo.
echo 🚀 Lumina Finance — Deploying...
echo.

REM 1. Add all changes
git add -A

REM 2. Commit with timestamp
set TIMESTAMP=%date% %time:~0,5%
git commit -m "🚀 Deploy: %TIMESTAMP%" --allow-empty

REM 3. Push to GitHub → Render auto-deploys
git push origin main

echo.
echo ✅ Code pushed to GitHub!
echo ⏳ Render.com is now building and deploying automatically...
echo 📊 Monitor at: https://dashboard.render.com
echo.
pause
