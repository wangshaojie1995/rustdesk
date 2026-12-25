New-Item -ItemType Directory -Force $env:OUT | Out-Null
Get-CimInstance Win32_OperatingSystem | Format-List Caption, Version, BuildNumber, OSArchitecture
if (Get-Command Install-WindowsFeature -ErrorAction SilentlyContinue) {
  Get-WindowsFeature Server-Media-Foundation | Format-Table Name, InstallState
  Install-WindowsFeature Server-Media-Foundation | Format-List Success, RestartNeeded, ExitCode
}
foreach ($d in 'mfplat','mfcore','mfreadwrite','mfsensorgroup','FrameServer','FrameServerClient','FrameServerMonitor') {
  $p = "$env:windir\System32\$d.dll"
  '{0,-20} {1}' -f $d, $(if (Test-Path $p) { (Get-Item $p).VersionInfo.ProductVersion } else { 'MISSING' })
}
Get-Service FrameServer, FrameServerMonitor -ErrorAction SilentlyContinue | Format-Table Name, Status, StartType
foreach ($k in 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\webcam',
               'HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\webcam',
               'HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\webcam\NonPackaged') {
  if (!(Test-Path $k)) { New-Item -Force $k | Out-Null }
  "$k was $((Get-ItemProperty $k).Value)"
  Set-ItemProperty $k Value Allow
}
Get-ChildItem 'C:\Program Files (x86)\Windows Kits\10\Debuggers\*\cdb.exe' -ErrorAction SilentlyContinue | Select-Object -Expand FullName
exit 0
