@echo off
setlocal
set "ADB=C:\Users\<WIN_USER>\AppData\Local\Android\Sdk\platform-tools\adb.exe"
set "APK=C:\Users\<WIN_USER>\Documents\codebase\O-KAM-PRO\android-project\app\build\outputs\apk\debug\app-debug.apk"

echo ==== auto-deploy loop (waits for device online) ====
for /L %%i in (1,1,90) do (
  rem Match any serial in state "device" rather than a fixed one. The
  rem serial is a device identifier and must not be committed here; the
  rem bash port resolves it in lib/device.sh.
  "%ADB%" devices | findstr /R /C:"[0-9A-Za-z]*[ ]*device" >NUL
  if not errorlevel 1 (
    echo DEVICE ONLINE, installing APK...
    "%ADB%" install -r "%APK%"
    echo install exit: %ERRORLEVEL%
    "%ADB%" shell am start -n com.okampro.replace/.MainActivity
    goto :done
  )
  timeout /t 2 /nobreak >NUL
)
echo ==== device did not come online within the window ====
:done
endlocal
