#Requires -Version 7.2
<#
.SYNOPSIS
Measure the local Windows one-file build on a quiet desktop.
.DESCRIPTION
The Qt child announces its PID after setup and quits through its event loop after 30 s.
The benchmark leaves its isolated, non-user profile under the ignored build directory.
.PARAMETER ExePath
Optional isolated one-file build. Defaults to dist\GlobalRewriter.exe in the project.
#>
[CmdletBinding()]
param([string]$ExePath)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
if (-not $IsWindows) { throw 'GlobalRewriter requires Windows.' }

$root = Split-Path -Parent $PSScriptRoot
if (-not $ExePath) { $ExePath = Join-Path $root 'dist\GlobalRewriter.exe' }
$exe = Get-Item -LiteralPath $ExePath

# PROCESS_MEMORY_COUNTERS_EX2 exposes resident private pages separately from commit.
if (-not ('RewriterFootprint' -as [type])) {
    Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
public static class RewriterFootprint {
    [StructLayout(LayoutKind.Sequential)]
    private struct Counters {
        internal uint Size, PageFaultCount;
        internal UIntPtr PeakWorkingSetSize, WorkingSetSize, QuotaPeakPagedPoolUsage, QuotaPagedPoolUsage;
        internal UIntPtr QuotaPeakNonPagedPoolUsage, QuotaNonPagedPoolUsage, PagefileUsage, PeakPagefileUsage;
        internal UIntPtr PrivateUsage, PrivateWorkingSetSize;
        internal ulong SharedCommitUsage;
    }
    [DllImport("kernel32.dll")]
    private static extern bool K32GetProcessMemoryInfo(IntPtr process, ref Counters counters, uint size);

    public static ulong? PrivateWorkingSet(IntPtr process) {
        var counters = new Counters { Size = (uint)Marshal.SizeOf<Counters>() };
        if (!K32GetProcessMemoryInfo(process, ref counters, counters.Size)) return null;
        return counters.PrivateWorkingSetSize.ToUInt64();
    }
}
'@
}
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
            throw "Launcher exited before readiness (code $($launcher.ExitCode)). Check for another footprint run."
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
    $guiResident = [RewriterFootprint]::PrivateWorkingSet($gui.Handle)
    $launcherResident = [RewriterFootprint]::PrivateWorkingSet($launcher.Handle)
    $resident = if ($null -ne $guiResident -and $null -ne $launcherResident) {
        $guiResident + $launcherResident
    }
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
        LauncherPrivateWorkingSetBytes = $launcherResident
        GuiPrivateWorkingSetBytes = $guiResident
        TotalPrivateWorkingSetBytes = $resident
        TotalPrivateWorkingSetMiB = if ($null -ne $resident) { [math]::Round($resident / 1MB, 3) }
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
