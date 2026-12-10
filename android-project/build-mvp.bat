@echo off
setlocal
set "JAVA_HOME=C:\Users\<WIN_USER>\.jdks\jdk-21.0.12+8"

echo ==== JAVA_HOME=%JAVA_HOME% ====
"%JAVA_HOME%\bin\java.exe" -version 2>&1
echo.
echo ==== gradlew.bat assembleDebug ====
call gradlew.bat assembleDebug --no-daemon
set "BUILD_EXIT=%ERRORLEVEL%"
echo.
echo ==== build exit code: %BUILD_EXIT% ====
endlocal & exit /b %BUILD_EXIT%
