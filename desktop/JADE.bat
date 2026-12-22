@echo off
setlocal
title JADE
wsl.exe -- bash -lc "exec ~/jade-1.2.0-RC3/run-oneclick.sh"
if errorlevel 1 pause
