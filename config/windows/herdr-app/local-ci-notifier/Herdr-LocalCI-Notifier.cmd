@echo off
powershell.exe -NoProfile -WindowStyle Hidden -File "%~dp0Herdr-LocalCI-Notifier.ps1" %*
exit /b %errorlevel%
