@echo off
setlocal
set "NoDefaultCurrentDirectoryInExePath=1"
echo RYUO IV Doctor - read-only inspection
echo.
for %%P in (py.exe) do if "%%~$PATH:P"=="" goto usepython
py.exe -3 -I -B "%~dp0ryuo_doctor.py" diagnose
goto done
:usepython
for %%P in (python.exe) do if "%%~$PATH:P"=="" goto nopython
python.exe -I -B "%~dp0ryuo_doctor.py" diagnose
goto done
:nopython
echo Install Python 3 from python.org and Android SDK Platform-Tools from Google.
pause
endlocal & exit /b 2
:done
set "rc=%ERRORLEVEL%"
echo.
echo If ADB is not on PATH, see README.md for the --adb command.
pause
endlocal & exit /b %rc%
