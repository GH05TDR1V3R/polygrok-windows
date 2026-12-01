# Prueba combinaciones de ciadpi contra data-api.polymarket.com (puerto 1081, no toca el bot)
$ErrorActionPreference = "SilentlyContinue"
Set-Location $PSScriptRoot
$exe = Join-Path $PSScriptRoot "bin\ciadpi.exe"
Write-Host "`n== ciadpi en marcha ahora mismo ==" -ForegroundColor Cyan
Get-CimInstance Win32_Process -Filter "name='ciadpi.exe'" | ForEach-Object { Write-Host "  PID $($_.ProcessId): $($_.CommandLine)" }
$sets = @(
  "-o 1+s -q 1",
  "-o 1+s",
  "-d 1+s",
  "-d 1 -s 1+s",
  "-s 1+s -d 3+s",
  "-q 1+s",
  "-o 1+s -q 1 -r 1+s",
  "-d 1+s -r 1+s",
  "-s 1 -o 1 -d 1 -r 1+s",
  "-f -1 -t 8 -s 1+s"
)
$ok = @()
foreach ($a in $sets) {
  $p = Start-Process -FilePath $exe -ArgumentList ("--ip 127.0.0.1 --port 1081 " + $a) -WindowStyle Hidden -PassThru
  Start-Sleep -Milliseconds 800
  $r = & curl.exe -s -m 8 -o NUL -w "%{http_code}" -x socks5h://127.0.0.1:1081 "https://data-api.polymarket.com/activity?user=0x0000000000000000000000000000000000000000&type=TRADE&limit=1"
  Stop-Process -Id $p.Id -Force
  if ($r -eq "200") { Write-Host ("  OK   " + $a) -ForegroundColor Green; $ok += $a } else { Write-Host ("  FALLA ($r)  " + $a) -ForegroundColor Red }
}
$d = & curl.exe -s -m 8 -o NUL -w "%{http_code}" "https://data-api.polymarket.com/activity?user=0x0000000000000000000000000000000000000000&type=TRADE&limit=1"
Write-Host "`nSin proxy: $d"
if ($ok.Count -gt 0) { Write-Host "`nPon en config\.env:  CIADPI_ARGS=$($ok[0])" -ForegroundColor Green } else { Write-Host "`nNinguna combinacion pasa: hara falta VPN o desactivar ENABLE_WHALE_TRACKING" -ForegroundColor Yellow }

Write-Host "`n== Respuesta completa del servidor (via ciadpi del bot, puerto 1080) ==" -ForegroundColor Cyan
& curl.exe -s -i -m 10 -x socks5h://127.0.0.1:1080 "https://data-api.polymarket.com/activity?user=0x0000000000000000000000000000000000000000&type=TRADE&limit=1" | Select-Object -First 25
Write-Host "`n== Comparacion: CLOB y Gamma por el mismo proxy ==" -ForegroundColor Cyan
Write-Host ("  clob  /time : " + (& curl.exe -s -m 8 -o NUL -w "%{http_code}" -x socks5h://127.0.0.1:1080 "https://clob.polymarket.com/time"))
Write-Host ("  gamma /markets: " + (& curl.exe -s -m 8 -o NUL -w "%{http_code}" -x socks5h://127.0.0.1:1080 "https://gamma-api.polymarket.com/markets?limit=1"))
Write-Host ("  data  /positions: " + (& curl.exe -s -m 8 -o NUL -w "%{http_code}" -x socks5h://127.0.0.1:1080 "https://data-api.polymarket.com/positions?user=0x0000000000000000000000000000000000000000&limit=1"))
