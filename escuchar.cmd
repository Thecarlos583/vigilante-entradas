@echo off
title Vigilante de entradas - no cerrar
echo Escuchando avisos. Deja esta ventana abierta, puedes minimizarla.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0escucha_pc.ps1"
pause
