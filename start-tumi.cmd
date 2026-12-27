@echo off
rem Double-click to start Tumi and ngrok. Close the window to stop both.
rem   start-tumi.cmd stop   stops a copy that is still running
if /i "%~1"=="stop" (
  powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\start-tumi.ps1" -Stop
  exit /b
)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\start-tumi.ps1" %*
