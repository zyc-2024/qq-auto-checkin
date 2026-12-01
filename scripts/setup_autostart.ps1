# 把打卡脚本注册为"登录 Windows 时自动启动"的计划任务。
#
# 用法（普通 PowerShell 即可，不需要管理员）：
#   powershell -ExecutionPolicy Bypass -File scripts\setup_autostart.ps1
# 取消：
#   powershell -ExecutionPolicy Bypass -File scripts\setup_autostart.ps1 -Remove

param(
    [switch]$Remove
)

$ErrorActionPreference = 'Stop'
$TaskName = 'QQAutoCheck'
$Root = Split-Path -Parent $PSScriptRoot

if ($Remove) {
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false -ErrorAction SilentlyContinue
    Write-Host "已删除计划任务 $TaskName"
    exit 0
}

$vbs = Join-Path $Root 'scripts\start_all.vbs'
if (-not (Test-Path $vbs)) {
    throw "找不到 $vbs"
}

# 记录 pythonw.exe 的绝对路径，供 VBS 启动使用（系统里可能装了多个 Python）
$python = (Get-Command python.exe -ErrorAction Stop).Source
$pythonw = Join-Path (Split-Path $python) 'pythonw.exe'
if (-not (Test-Path $pythonw)) {
    $pythonw = $python
}
Set-Content -Path (Join-Path $Root 'scripts\pythonw.txt') -Value $pythonw -Encoding ASCII

$action = New-ScheduledTaskAction -Execute 'wscript.exe' -Argument "`"$vbs`"" -WorkingDirectory $Root
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -RestartCount 3 `
    -RestartInterval (New-TimeSpan -Minutes 1) `
    -ExecutionTimeLimit ([TimeSpan]::Zero) `
    -MultipleInstances IgnoreNew

Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Settings $settings -RunLevel Limited -Force | Out-Null
Write-Host "✅ 已创建计划任务 $TaskName"
Write-Host "   启动内容：NapCat（隐藏）+ main.py（隐藏）"
Write-Host "   触发：当前用户登录 Windows 时自动启动"
Write-Host "   日志：$Root\logs\qqcheck.log、$Root\logs\napcat.log"
Write-Host ""
Write-Host "提示：电脑需要保持开机且不进入睡眠，否则 00:00:00 无法发送。"
Write-Host "      可用 powercfg /change standby-timeout-ac 0 关闭自动睡眠。"
