# Runs every host test in this folder. No Arduino, no COM port needed.
#   pwsh -File sim\run_all.ps1
$here = $PSScriptRoot
$py   = "C:\Users\user\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe"

$gpp = (Get-Command g++ -ErrorAction SilentlyContinue).Source
if (-not $gpp) { $gpp = "C:\Program Files\JetBrains\CLion 2024.2.1\bin\mingw\bin\g++.exe" }

$fail = 0
Push-Location $here

Write-Host "=== 1/4 link frame layout (real LinkPacket.h) ===" -ForegroundColor Cyan
& $gpp -std=c++11 -Wall -Wextra -I stub -I .. test_link.cpp -o test_link.exe
if ($LASTEXITCODE -eq 0) { .\test_link.exe; if ($LASTEXITCODE -ne 0) { $fail++ } } else { $fail++ }

Write-Host "=== 2/4 gateway decode (real LadderSensors.cpp) ===" -ForegroundColor Cyan
& $gpp -std=c++11 -Wall -Wextra -I stub -I .. -include stub/Weight.h -include stub/MEMS3AXIS.h test_link_decode.cpp ../LadderSensors.cpp ../WeightSensor.cpp -o test_link_decode.exe
if ($LASTEXITCODE -eq 0) { .\test_link_decode.exe; if ($LASTEXITCODE -ne 0) { $fail++ } } else { $fail++ }

Write-Host "=== 3/4 PC bridge server (simulated serial) ===" -ForegroundColor Cyan
& $py test_pc_server.py
if ($LASTEXITCODE -ne 0) { $fail++ }

Write-Host "=== 4/4 dashboard JS syntax (both copies) ===" -ForegroundColor Cyan
node extract_dashboard.mjs
node --check out/dashboard_esp.js; if ($LASTEXITCODE -ne 0) { $fail++ } else { Write-Host "  ok    ESP dashboard parses" }
node --check out/dashboard_pc.js;  if ($LASTEXITCODE -ne 0) { $fail++ } else { Write-Host "  ok    PC dashboard parses" }

Pop-Location
if ($fail -eq 0) { Write-Host "ALL HOST TESTS PASSED" -ForegroundColor Green }
else { Write-Host "$fail TEST GROUP(S) FAILED" -ForegroundColor Red }
exit $fail
