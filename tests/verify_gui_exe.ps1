# 启动打包后的 GUI，确认窗口进程能稳定存活，然后关闭
param(
    [string]$Exe = "D:\ai\claude\yamaxun\dist\AmazonSpider.exe",
    [int]$WaitSeconds = 25
)

if (-not (Test-Path $Exe)) {
    Write-Output "EXE_NOT_FOUND $Exe"
    exit 1
}

$p = Start-Process -FilePath $Exe -PassThru
Start-Sleep -Seconds $WaitSeconds

if ($p.HasExited) {
    Write-Output ("EXITED code=" + $p.ExitCode)
    exit 1
}

Write-Output "GUI_RUNNING pid=$($p.Id)"
Stop-Process -Id $p.Id -Force
Write-Output "GUI_STOPPED"
exit 0
