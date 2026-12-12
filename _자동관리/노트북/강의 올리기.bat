@echo off
rem Drag lecture files (mp4/mp3/m4a/wav) onto this file. Transcription runs on GitHub.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0knuts-send.ps1" %*
