$ErrorActionPreference = 'Stop'
$project = $PSScriptRoot
$hermes = Join-Path $env:LOCALAPPDATA 'hermes/bin/hermes.exe'
$keyLine = Get-Content (Join-Path $project '.env') | Where-Object { $_ -like 'HERMES_KEY=*' }
if (-not $keyLine) { throw 'Thiếu HERMES_KEY trong .env' }
$env:API_SERVER_KEY = $keyLine.Substring(11).Trim()
$env:API_SERVER_ENABLED = 'true'
$env:API_SERVER_HOST = '127.0.0.1'
$env:API_SERVER_PORT = '8643'
if (Get-NetTCPConnection -LocalPort 8643 -State Listen -ErrorAction SilentlyContinue) {
  throw 'Cổng Hermes 8643 đang được dùng. Kiểm tra phiên đang chạy trước khi khởi động.'
}
$nodeCmd = Get-Command node -ErrorAction SilentlyContinue
$node = if ($nodeCmd) { $nodeCmd.Source } else {
  Get-ChildItem -Path (Join-Path $env:LOCALAPPDATA 'hermes\tools') -Filter 'node.exe' -Recurse -Depth 2 -ErrorAction SilentlyContinue | Select-Object -First 1 -ExpandProperty FullName
}
if (-not $node) { throw 'Không tìm thấy Node.js 24 trở lên.' }
$gateway = Start-Process -FilePath $hermes -ArgumentList '-p','topcomleader','gateway','run' -WindowStyle Hidden -PassThru
try {
  Push-Location $project
  try { & $node --env-file=.env server.mjs } finally { Pop-Location }
} finally {
  if (-not $gateway.HasExited) { $gateway.Kill() }
}
