@echo off
net session >nul 2>&1
if errorlevel 1 (
  powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
  exit /b
)
netsh advfirewall firewall delete rule name="RiftScreen" >nul 2>&1
netsh advfirewall firewall delete rule name="LanDisplay" >nul 2>&1
netsh advfirewall firewall add rule name="RiftScreen" dir=in action=allow protocol=TCP localport=8765,8766 profile=private,domain
echo.
echo Done: inbound TCP ports 8765 and 8766 are allowed on Private and Domain networks.
echo If your Wi-Fi is marked as Public, switch it to Private in Windows Settings - Network.
pause
