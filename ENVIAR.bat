@echo off
setlocal
title Wugen - enviar personagens Jump Force
chcp 65001 >nul <nul
cd /d "%~dp0"
if exist "enviar_jump_force.py" goto temscript
echo.
echo Extraia o arquivo .zip inteiro para uma pasta antes de abrir o ENVIAR.bat.
echo.
pause
exit /b 1

:temscript
if exist "python\pronto.txt" goto rodar
set "VER=3.13.17"
set "ARQ=amd64"
set "SHA=9e35319bffedab8b36ad44d8f377cb4f1733bcec257a0b6d04d94f01486ddb38"
set "MAQ=%PROCESSOR_ARCHITECTURE%"
if defined PROCESSOR_ARCHITEW6432 set "MAQ=%PROCESSOR_ARCHITEW6432%"
if /i "%MAQ%"=="x86" set "ARQ=win32"
if /i "%MAQ%"=="x86" set "SHA=4afd37bc88ed1391209a4c58deb902cd0741a476692412b23d340aff6e9285e7"
if /i "%MAQ%"=="ARM64" set "ARQ=arm64"
if /i "%MAQ%"=="ARM64" set "SHA=7b58787a047b400edbfcb539aa3cdb4e2ed77bf0f22cae42b7c01cedd7dd6614"
echo.
echo Primeira vez: baixando o Python %VER% de python.org (11 MB).
echo Ele fica so nesta pasta; nada e instalado no Windows.
echo.
set "PSModulePath="
powershell -NoProfile -Command "$ErrorActionPreference='Stop'; $ProgressPreference='SilentlyContinue'; try { [Net.ServicePointManager]::SecurityProtocol=[Net.SecurityProtocolType]::Tls12; $z=Join-Path (Get-Location).ProviderPath 'python.zip'; $d=Join-Path (Get-Location).ProviderPath 'python'; if (Test-Path -LiteralPath $d) { Remove-Item -LiteralPath $d -Recurse -Force }; Invoke-WebRequest -UseBasicParsing -Uri ('https://www.python.org/ftp/python/'+$env:VER+'/python-'+$env:VER+'-embed-'+$env:ARQ+'.zip') -OutFile $z; if ((Get-FileHash -LiteralPath $z -Algorithm SHA256).Hash -ne $env:SHA) { throw 'o arquivo baixado nao confere' }; Expand-Archive -LiteralPath $z -DestinationPath $d; Remove-Item -LiteralPath $z; Set-Content -LiteralPath (Join-Path $d 'pronto.txt') -Value $env:VER } catch { Write-Host ('ERRO: '+$_.Exception.Message); exit 1 }" <nul
if not errorlevel 1 goto rodar
echo.
echo Nao consegui preparar o Python. Confira a internet e abra de novo.
echo.
pause
exit /b 1

:rodar
"python\python.exe" "enviar_jump_force.py"
echo.
pause
