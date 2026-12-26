@echo off
setlocal
title JADE
wsl.exe -- bash -lc "exec ~/jade-1.2.1/run-oneclick.sh"
if errorlevel 1 pause
