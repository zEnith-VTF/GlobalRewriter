#Requires -Version 7.2
<#
.SYNOPSIS
Measure the local Windows one-file build. Run from a quiet desktop with the app closed.
.DESCRIPTION
The Qt child announces its PID after setup and quits through its event loop after 30 s.
The benchmark leaves its isolated, non-user profile under the ignored build directory.
#>
[CmdletBinding()]
param()

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
if (-not $IsWindows) { throw 'GlobalRewriter requires Windows.' }

$root = Split-Path -Parent $PSScriptRoot
$exe = Get-Item -LiteralPath (Join-Path $root 'dist\GlobalRewriter.exe')
$profileDir = Join-Path $root ('build\footprint\' + [guid]::NewGuid().ToString('N'))
$null = New-Item -ItemType Directory -Path $profileDir
$logFile = Join-Path $profileDir 'GlobalRewriter\logs\rewriter.log'
$start = [System.Diagnostics.ProcessStartInfo]::new($exe.FullName, '--measure-footprint')
$start.WorkingDirectory = $profileDir
$start.UseShellExecute = $false
$start.WindowStyle = [System.Diagnostics.ProcessWindowStyle]::Hidden
$start.CreateNoWindow = $true
foreach ($name in 'APPDATA','LOCALAPPDATA','TEMP','TMP') {
    $start.Environment[$name] = $profileDir
}
$null = $start.Environment.Remove('REWRITER_API_KEY')

$warmupSeconds = 18
$sampleSeconds = 8
$launcher = [System.Diagnostics.Process]::Start($start)
$gui = $null
try {
    $startup = [System.Diagnostics.Stopwatch]::StartNew()
    while ($startup.Elapsed.TotalSeconds -lt 60) {
        if ($launcher.HasExited) {
            throw "Launcher exited before readiness (code $($launcher.ExitCode)). Close any running instance and check the build."
        }
        if (Test-Path -LiteralPath $logFile) {
            $log = Get-Content -LiteralPath $logFile -Raw -Encoding utf8
            if ($log -match 'Footprint ready GUI PID=(\d+)') {
                $gui = Get-Process -Id ([int]$Matches[1])
                if ($gui.Path -ne $exe.FullName -or $gui.Id -eq $launcher.Id) {
                    throw 'Expected the Qt child of the one-file executable.'
                }
                break
            }
        }
        Start-Sleep -Milliseconds 100
    }
    if ($null -eq $gui) { throw 'Timed out waiting for the Qt readiness marker.' }

    Start-Sleep -Seconds $warmupSeconds
    $launcher.Refresh()
    $gui.Refresh()
    $cpuStart = $launcher.TotalProcessorTime + $gui.TotalProcessorTime
    $clock = [System.Diagnostics.Stopwatch]::StartNew()
    Start-Sleep -Seconds $sampleSeconds
    $launcher.Refresh()
    $gui.Refresh()
    if ($gui.HasExited -or $launcher.HasExited) { throw 'Process exited during sampling.' }
    $cpuEnd = $launcher.TotalProcessorTime + $gui.TotalProcessorTime
    $clock.Stop()
    $cores = [Environment]::ProcessorCount
    $cpuSeconds = ($cpuEnd - $cpuStart).TotalSeconds
    $private = $gui.PrivateMemorySize64 + $launcher.PrivateMemorySize64
    $working = $gui.WorkingSet64 + $launcher.WorkingSet64
    $result = [ordered]@{
        WindowsVersion = [Environment]::OSVersion.Version.ToString()
        OSArchitecture = [System.Runtime.InteropServices.RuntimeInformation]::OSArchitecture.ToString()
        PowerShellVersion = $PSVersionTable.PSVersion.ToString()
        ExeBytes = $exe.Length
        ExeMiB = [math]::Round($exe.Length / 1MB, 3)
        ExeMB = [math]::Round($exe.Length / 1000000, 3)
        WarmupSeconds = $warmupSeconds
        SampleSeconds = [math]::Round($clock.Elapsed.TotalSeconds, 4)
        LogicalProcessors = $cores
        CpuSeconds = $cpuSeconds
        AverageCpuPercent = [math]::Round(100 * $cpuSeconds / $clock.Elapsed.TotalSeconds / $cores, 6)
        LauncherPid = $launcher.Id
        GuiPid = $gui.Id
        LauncherPrivateMemorySize64 = $launcher.PrivateMemorySize64
        GuiPrivateMemorySize64 = $gui.PrivateMemorySize64
        TotalPrivateBytes = $private
        TotalPrivateMiB = [math]::Round($private / 1MB, 3)
        LauncherWorkingSet64 = $launcher.WorkingSet64
        GuiWorkingSet64 = $gui.WorkingSet64
        SumWorkingSetBytes = $working
        SumWorkingSetMiB = [math]::Round($working / 1MB, 3)
    }
    if (-not $launcher.WaitForExit(20000) -or $launcher.ExitCode -ne 0 -or -not $gui.HasExited) {
        throw 'The measurement did not end with a normal one-file shutdown.'
    }
    if (-not (Select-String -LiteralPath $logFile -SimpleMatch 'Application shut down cleanly' -Quiet)) {
        throw 'No clean shutdown record. Discard the measurement.'
    }
    $result.CleanExit = $true
    $result | ConvertTo-Json
} finally {
    # An interrupted measurement also self-terminates. Never kill another tray instance.
    if ($null -ne $gui) { $gui.Dispose() }
    $launcher.Dispose()
}
