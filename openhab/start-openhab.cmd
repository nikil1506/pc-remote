@echo off
rem Set JAVA_HOME (Java 21) and OPENHAB_HOME first. The web page is reachable from this PC only.
set "OPENHAB_HTTP_ADDRESS=127.0.0.1"
call "%OPENHAB_HOME%\start.bat" server
