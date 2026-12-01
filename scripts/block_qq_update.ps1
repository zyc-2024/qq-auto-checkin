# 阻止 QQ 自动更新到 54395（NapCat 不支持的版本）。
# 需要以管理员身份运行：
#   powershell -ExecutionPolicy Bypass -File scripts\block_qq_update.ps1
# 取消：手动删除 C:\Windows\System32\drivers\etc\hosts 里对应的两行。

$ErrorActionPreference = 'Stop'

$principal = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    Write-Host '[ERROR] 请右键“以管理员身份运行” PowerShell，再执行本脚本。' -ForegroundColor Red
    exit 1
}

$hosts = Join-Path $env:WINDIR 'System32\drivers\etc\hosts'
$entries = @(
    '127.0.0.1 qqdl.gtimg.cn',
    '127.0.0.1 qq-web.cdn-go.cn'
)
$text = Get-Content $hosts -Raw -ErrorAction SilentlyContinue
foreach ($entry in $entries) {
    if ($text -notmatch [regex]::Escape($entry)) {
        Add-Content -Path $hosts -Value "`r`n$entry" -Encoding ASCII
        Write-Host "已添加: $entry"
    } else {
        Write-Host "已存在: $entry"
    }
}
ipconfig /flushdns | Out-Null
Write-Host 'QQ 更新域名已阻止。' -ForegroundColor Green
