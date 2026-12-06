# flash.ps1 - compile + upload SmartLadder with the arduino-cli that ships
# inside Arduino IDE 2.x. Works even when the IDE cannot list ports
# (Windows 11 24H2 / 26H2 removed wmic.exe, which the IDE backend calls).
#
#   powershell -ExecutionPolicy Bypass -File tools\flash.ps1 -List
#   powershell -ExecutionPolicy Bypass -File tools\flash.ps1 -Board nano
#   powershell -ExecutionPolicy Bypass -File tools\flash.ps1 -Board esp -CompileOnly
param(
  [ValidateSet("nano","esp")] [string]$Board = "nano",
  [string]$Port,
  [string]$Sketch,
  [switch]$CompileOnly,
  [switch]$List,
  [string]$BuildPath
)

$here = $PSScriptRoot
$cli  = Join-Path $env:LOCALAPPDATA "Programs\Arduino IDE\resources\app\lib\backend\resources\arduino-cli.exe"
if (-not (Test-Path $cli)) { Write-Host "arduino-cli not found at $cli" -ForegroundColor Red; exit 1 }

if (-not $BuildPath) { $BuildPath = Join-Path $here ".build" }
New-Item -ItemType Directory -Force $BuildPath | Out-Null

if (-not $Sketch) {
  $Sketch = Join-Path (Split-Path $here -Parent) "SmartLadder"
  if (-not (Test-Path $Sketch)) { $Sketch = "$env:USERPROFILE\Desktop\Work Files\IERG4230-Project-feature-event-log\SmartLadder" }
}

Write-Host "=== ports arduino-cli can see ===" -ForegroundColor Cyan
& $cli board list --discovery-timeout 5s
if ($List) { exit 0 }

if (-not $Port) {
  $line = (& $cli board list --format json --discovery-timeout 5s | ConvertFrom-Json).detected_ports |
          Where-Object { $_.port.protocol -eq "serial" } | Select-Object -First 1
  if (-not $line) { Write-Host "No serial port found - plug the board in (SW1 ON)." -ForegroundColor Red; exit 1 }
  $Port = $line.port.address
}

$fqbn = if ($Board -eq "esp") { "esp8266:esp8266:nodemcuv2" } else { "arduino:avr:nano:cpu=atmega328" }
if ($Board -eq "esp") {
  # the ESP8266 core is installed in a private data dir next to this package
  $priv = Join-Path (Split-Path (Split-Path $here -Parent) -Parent) ".arduino"
  if (Test-Path (Join-Path $priv "packages\esp8266")) { $env:ARDUINO_DIRECTORIES_DATA = $priv }
}
Write-Host ""
Write-Host "sketch : $Sketch"
Write-Host "board  : $Board  ($fqbn)"
Write-Host "port   : $Port"
Write-Host ""

& $cli compile --fqbn $fqbn --build-path $BuildPath $Sketch
if ($LASTEXITCODE -ne 0) { Write-Host "compile failed" -ForegroundColor Red; exit $LASTEXITCODE }

if ($CompileOnly) { Write-Host "compile only - nothing uploaded" -ForegroundColor Yellow; exit 0 }

& $cli upload --fqbn $fqbn -p $Port --build-path $BuildPath $Sketch
if ($LASTEXITCODE -ne 0) {
  Write-Host ""
  Write-Host "upload failed. On clone Nanos pick the old bootloader:" -ForegroundColor Yellow
  Write-Host "  -Board nano with fqbn arduino:avr:nano:cpu=atmega328old (edit the script)"
  exit $LASTEXITCODE
}
Write-Host "uploaded OK" -ForegroundColor Green
