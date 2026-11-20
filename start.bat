@echo off
rem Starts MultiBooruUploader and opens it in your browser.
rem First run: creates the app's own Python environment (.venv) with the best Python found,
rem or, if none is installed, offers to download one (python-download.txt; it asks first).
rem Every run: installs any missing requirements. Other Python projects aren't affected.
rem Close this window (or press Ctrl+C) to stop the app.
setlocal
cd /d "%~dp0"

rem The Python versions to look for, best first (3.14 is recommended). 3.11 is the oldest
rem the app runs on.
set "MBU_PYTHONS=3.14 3.13 3.12 3.11"
set "MBU_VERSION_OK=import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)"
rem Windows' own tools, by full path, so no other program of the same name is used.
set "MBU_WIN=%SystemRoot%"
if not defined MBU_WIN set "MBU_WIN=%windir%"
if not defined MBU_WIN set "MBU_WIN=C:\Windows"
set "MBU_SYS=%MBU_WIN%\System32"

if exist ".venv\" goto :check_venv

echo Setting up for first use...
call :find_python && goto :have_python
call :fetch_python
if errorlevel 2 goto :stop
if errorlevel 1 goto :no_python
:have_python
echo Using:
%MBU_PY% --version
%MBU_PY% -m venv .venv || goto :error
goto :install

:check_venv
rem An environment made earlier must use a supported Python that is still installed.
rem It is never deleted or replaced here: it's the user's to remove.
".venv\Scripts\python.exe" -c "%MBU_VERSION_OK%" >nul 2>&1 || goto :old_venv

:install
rem Installs anything new in requirements.txt (quick when nothing is missing).
".venv\Scripts\python.exe" -m pip install -q --disable-pip-version-check -r requirements.txt || goto :error
rem Auto-Tag's libraries aren't installed here: the app installs them into an environment of
rem their own the first time someone uses Auto-Tag, after asking.

set MBU_OPEN_BROWSER=1
".venv\Scripts\python.exe" app.py
rem Keep the window open after an error, so its message can be read.
if errorlevel 1 (
    echo.
    echo MultiBooruUploader stopped. The reason is shown above.
    pause
)
goto :eof

:find_python
rem Through the Python launcher (py) first, so the version is chosen on purpose rather than
rem by whichever Python comes first in PATH. Then any newer Python 3, then "python", then a
rem Python this script downloaded earlier.
for %%V in (%MBU_PYTHONS%) do (
    py -%%V -c "" >nul 2>&1 && (set "MBU_PY=py -%%V" & exit /b 0)
)
py -3 -c "%MBU_VERSION_OK%" >nul 2>&1 && (set "MBU_PY=py -3" & exit /b 0)
python -c "%MBU_VERSION_OK%" >nul 2>&1 && (set "MBU_PY=python" & exit /b 0)
call :pinned_python || exit /b 1
if not exist "%MBU_PYDIR%\python.exe" exit /b 1
"%MBU_PYDIR%\python.exe" -I -c "%MBU_VERSION_OK%" >nul 2>&1 || exit /b 1
set "MBU_PY="%MBU_PYDIR%\python.exe""
exit /b 0

:pinned_python
rem This computer's line in python-download.txt: the archive's address and SHA-256, and the
rem folder it goes in (in the per-user MultiBooruUploader folder, beside Auto-Tag's files).
set "MBU_ARCH="
if /i "%PROCESSOR_ARCHITECTURE%"=="AMD64" set "MBU_ARCH=x86_64"
if /i "%PROCESSOR_ARCHITECTURE%"=="ARM64" set "MBU_ARCH=arm64"
if /i "%PROCESSOR_ARCHITEW6432%"=="AMD64" set "MBU_ARCH=x86_64"
if /i "%PROCESSOR_ARCHITEW6432%"=="ARM64" set "MBU_ARCH=arm64"
if not defined MBU_ARCH exit /b 1
if not exist "python-download.txt" exit /b 1
set "MBU_URL="
for /f "usebackq eol=# tokens=1-5" %%a in ("python-download.txt") do (
    if "%%a"=="windows" if "%%b"=="%MBU_ARCH%" (
        set "MBU_SIZE=%%c"
        set "MBU_SHA=%%d"
        set "MBU_URL=%%e"
    )
)
if not defined MBU_URL exit /b 1
set "MBU_HOME=%LOCALAPPDATA%"
if not defined MBU_HOME set "MBU_HOME=%USERPROFILE%\AppData\Local"
set "MBU_PYDIR=%MBU_HOME%\MultiBooruUploader\python\%MBU_SHA:~0,12%"
rem Each start downloads into a folder of its own, so two windows don't share one.
set "MBU_PART=%MBU_PYDIR%.partial-%RANDOM%%RANDOM%"
exit /b 0

:fetch_python
rem No suitable Python is installed: offer the one pinned in python-download.txt. It is
rem checked against its SHA-256 before it's unpacked, and nothing outside its own folder
rem changes (no administrator rights, PATH or registry).
call :pinned_python || exit /b 1
rem curl and tar come with Windows 10 version 1803 and newer.
set "MBU_TOOLS=yes"
for %%T in (curl.exe certutil.exe tar.exe findstr.exe) do if not exist "%MBU_SYS%\%%T" set "MBU_TOOLS="
if not defined MBU_TOOLS (
    echo.
    echo This version of Windows can't download Python by itself.
    exit /b 1
)
set /a "MBU_MB=%MBU_SIZE:~0,-6% + 1"
echo.
echo No Python 3.11 or newer was found on this computer.
echo The app can download its own copy of Python 3.14 (about %MBU_MB% MB, from the
echo python-build-standalone project's releases on GitHub) into your user's
echo MultiBooruUploader folder. It is checked before it's used, needs no administrator
echo rights, and doesn't change Windows or your other programs.
echo Or close this window and install Python yourself (README.md shows how).
choice /c YN /n /m "Download Python now? [Y/N] "
if errorlevel 2 exit /b 1
rem Only this download's own folders are ever removed here (an unusable earlier copy).
if exist "%MBU_PYDIR%\" if not exist "%MBU_PYDIR%\python.exe" rmdir /s /q "%MBU_PYDIR%"
set "MBU_WHY=other"
mkdir "%MBU_PART%" || goto :fetch_failed
echo Downloading Python...
set "MBU_WHY=connection"
rem Networks that block certificate revocation lookups would otherwise fail every download.
set "MBU_REVOKE="
"%MBU_SYS%\curl.exe" --help all 2>nul | "%MBU_SYS%\findstr.exe" /c:"--ssl-revoke-best-effort" >nul && set "MBU_REVOKE=--ssl-revoke-best-effort"
rem The pinned size caps the download, so nothing larger is ever written.
"%MBU_SYS%\curl.exe" -fL -# --proto "=https" --proto-redir "=https" --retry 2 --connect-timeout 30 --max-filesize %MBU_SIZE% %MBU_REVOKE% -o "%MBU_PART%\python.tar.gz" "%MBU_URL%"
rem curl's 63: larger than the pinned size, so not the expected file.
if errorlevel 64 goto :fetch_failed
if errorlevel 63 set "MBU_WHY=contents"
if errorlevel 1 goto :fetch_failed
set "MBU_GOT="
for /f "skip=1 delims=" %%h in ('""%MBU_SYS%\certutil.exe" -hashfile "%MBU_PART%\python.tar.gz" SHA256"') do (
    if not defined MBU_GOT set "MBU_GOT=%%h"
)
if defined MBU_GOT set "MBU_GOT=%MBU_GOT: =%"
set "MBU_WHY=contents"
if /i not "%MBU_GOT%"=="%MBU_SHA%" goto :fetch_failed
set "MBU_WHY=other"
"%MBU_SYS%\tar.exe" -xzf "%MBU_PART%\python.tar.gz" -C "%MBU_PART%" || goto :fetch_failed
"%MBU_PART%\python\python.exe" -I -c "%MBU_VERSION_OK%" || goto :fetch_failed
if exist "%MBU_PYDIR%\python.exe" goto :fetched
move "%MBU_PART%\python" "%MBU_PYDIR%" >nul || goto :fetch_failed
:fetched
rmdir /s /q "%MBU_PART%"
echo Python is ready.
set "MBU_PY="%MBU_PYDIR%\python.exe""
exit /b 0

:fetch_failed
echo.
if "%MBU_WHY%"=="connection" (
    echo Python couldn't be downloaded. Check the internet connection and start start.bat
    echo again, or install Python yourself: README.md shows how.
) else if "%MBU_WHY%"=="contents" (
    echo The downloaded Python didn't match its expected contents, so it wasn't used and
    echo nothing was installed. Try again later or from another network, or install
    echo Python yourself: README.md shows how.
) else (
    echo The downloaded Python couldn't be set up, so it wasn't used. Start start.bat
    echo again, or install Python yourself: README.md shows how.
)
if exist "%MBU_PART%\" rmdir /s /q "%MBU_PART%"
exit /b 2

:stop
pause
exit /b 1

:no_python
echo.
echo MultiBooruUploader needs Python 3.11 or newer; Python 3.14 is recommended.
echo Install it from https://www.python.org/downloads/ (README.md shows how), then
echo start start.bat again. Other Python versions you have can stay installed.
pause
exit /b 1

:old_venv
echo.
echo The .venv folder here was made with a Python older than 3.11, or with a Python that
echo is no longer installed, so the app can't use it. Nothing was changed.
echo To fix it: close this window, delete the .venv folder in this folder (or rename it,
echo for example to .venv-old), then start start.bat again. It is made again in a minute.
echo Your saved logins are not in that folder, so they are kept.
pause
exit /b 1

:error
echo.
echo Setup failed. The reason is shown above. If it stopped partway through the first
echo setup, delete the .venv folder in this folder and try again.
pause
exit /b 1
