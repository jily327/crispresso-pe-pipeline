@echo off
setlocal
title JADE
wsl.exe -- bash -lc "exec ~/jade-1.3.0/run-oneclick.sh"
if errorlevel 1 pause
