@echo off
powershell.exe -NoProfile -WindowStyle Hidden -File "%~dp0Herdr-LocalCI-Notifier.ps1" -ConfigPath "%~dp0notifier.json" %*
exit /b %errorlevel%
