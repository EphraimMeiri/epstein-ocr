# Crash-resilient system monitor: one CSV row every $Interval seconds, written with WriteThrough
# so rows reach the disk even if the machine bugchecks moments later.
# usage: powershell -NoProfile -ExecutionPolicy Bypass -File scripts\sysmon.ps1 -Out work\debug\sysmon.csv
param([string]$Out = "work\debug\sysmon.csv", [int]$Interval = 2)

$dir = Split-Path -Parent $Out
if ($dir -and -not (Test-Path $dir)) { New-Item -ItemType Directory -Force $dir | Out-Null }
$fs = [System.IO.FileStream]::new($Out, [System.IO.FileMode]::Append, [System.IO.FileAccess]::Write,
        [System.IO.FileShare]::ReadWrite, 4096, [System.IO.FileOptions]::WriteThrough)
$enc = [System.Text.UTF8Encoding]::new($false)
function W([string]$s) { $b = $enc.GetBytes($s + "`n"); $fs.Write($b, 0, $b.Length); $fs.Flush($true) }

$smiFields = "temperature.gpu,power.draw,clocks.gr,clocks.mem,utilization.gpu,memory.used,memory.total,pstate,clocks_throttle_reasons.active,pcie.link.gen.current,pcie.link.width.current"
W ("time,gpu_dedicated_MB,gpu_shared_MB,cpu_pct,avail_RAM_MB,committed_MB,commit_limit_MB," + ($smiFields -replace '\.', '_'))
$counters = @(
  '\GPU Adapter Memory(*)\Dedicated Usage',
  '\GPU Adapter Memory(*)\Shared Usage',
  '\Processor(_Total)\% Processor Time',
  '\Memory\Available MBytes',
  '\Memory\Committed Bytes',
  '\Memory\Commit Limit'
)
while ($true) {
  try {
    $s = (Get-Counter -Counter $counters -ErrorAction SilentlyContinue).CounterSamples
    $ded = ($s | Where-Object { $_.Path -like '*dedicated usage' } | Measure-Object CookedValue -Maximum).Maximum / 1MB
    $sha = ($s | Where-Object { $_.Path -like '*shared usage' } | Measure-Object CookedValue -Maximum).Maximum / 1MB
    $cpu = ($s | Where-Object { $_.Path -like '*% processor time' }).CookedValue
    $avail = ($s | Where-Object { $_.Path -like '*available mbytes' }).CookedValue
    $comm = ($s | Where-Object { $_.Path -like '*committed bytes' }).CookedValue / 1MB
    $lim = ($s | Where-Object { $_.Path -like '*commit limit' }).CookedValue / 1MB
    $smi = (& nvidia-smi --query-gpu=$smiFields --format=csv,noheader,nounits 2>$null) -replace '\s', ''
    $inv = [System.Globalization.CultureInfo]::InvariantCulture
    W ([string]::Format($inv, "{0},{1:F0},{2:F0},{3:F1},{4:F0},{5:F0},{6:F0},{7}", (Get-Date -Format 'HH:mm:ss.fff'), $ded, $sha, $cpu, $avail, $comm, $lim, $smi))
  } catch { W ("{0},ERROR,{1}" -f (Get-Date -Format 'HH:mm:ss.fff'), $_.Exception.Message) }
  Start-Sleep -Seconds $Interval
}
