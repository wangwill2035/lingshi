@echo off
chcp 936 >nul
set "CHROME=C:\Program Files\Google\Chrome\Application\chrome.exe"
echo Opening MHXY workbench on 114 ...
if exist "%CHROME%" (start "" "%CHROME%" --new-window "http://192.168.0.114:8000") else (start "" "http://192.168.0.114:8000")
exit
