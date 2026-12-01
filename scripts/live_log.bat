@echo off
cd /d "%~dp0.."
title QQ Auto Check - Live Log
powershell -NoProfile -Command "Get-Content 'logs\qqcheck.log' -Wait -Tail 60"
