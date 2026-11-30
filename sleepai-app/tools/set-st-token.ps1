# SmartThings CLI 개인 토큰(PAT)을 config.yaml에 저장한다. 토큰은 화면에 표시하지 않는다.
$path = Join-Path $env:APPDATA '@smartthings\cli\Config\config.yaml'
New-Item -ItemType Directory -Force (Split-Path $path) | Out-Null
$sec = Read-Host 'SmartThings 토큰을 붙여 넣고 Enter' -AsSecureString
$t = [Runtime.InteropServices.Marshal]::PtrToStringBSTR([Runtime.InteropServices.Marshal]::SecureStringToBSTR($sec)).Trim()
if ($t -notmatch '^[0-9a-fA-F-]{36}$') {
    Write-Host '토큰 형식이 아닙니다 (예: 1234abcd-....). 다시 실행하세요.' -ForegroundColor Red
    exit 1
}
[IO.File]::WriteAllText($path, "default:`n  token: $t`n")
Write-Host "저장됨: $path" -ForegroundColor Green
