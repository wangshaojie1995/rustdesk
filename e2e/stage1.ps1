Remove-Item C:\vcam\stop -ErrorAction SilentlyContinue
$exe = "$PWD\e2e\camtest\target\release\camtest.exe"
Copy-Item $exe, ($exe -replace 'exe$','pdb') $env:OUT -ErrorAction SilentlyContinue
foreach ($acc in 'all','user') {
  $cam = Start-Process C:\vcam\start.exe -ArgumentList 'C:\vcam\stop',$acc -PassThru -NoNewWindow -RedirectStandardOutput "$env:OUT\vcam-$acc.txt"
  Start-Sleep 6
  Get-Content "$env:OUT\vcam-$acc.txt"
  if (!$cam.HasExited) { "virtual camera is up ($acc)"; break }
}
Get-Service FrameServer, FrameServerMonitor -ErrorAction SilentlyContinue | Format-Table Name, Status
Get-PnpDevice -Class Camera, Image -ErrorAction SilentlyContinue | Format-Table Status, Class, FriendlyName
$cdb = Get-ChildItem 'C:\Program Files (x86)\Windows Kits\10\Debuggers\*\cdb.exe' -ErrorAction SilentlyContinue |
  Where-Object { $_.FullName -match $(if ($env:PLAT -eq 'ARM64') { 'arm64' } else { '\\x64\\' }) } | Select-Object -First 1
$dumps = "$env:OUT\dumps"; New-Item -ItemType Directory -Force $dumps | Out-Null
$k = 'HKLM:\SOFTWARE\Microsoft\Windows\Windows Error Reporting\LocalDumps\camtest.exe'
New-Item -Force $k | Out-Null
Set-ItemProperty $k DumpFolder $dumps; Set-ItemProperty $k DumpType 1 -Type DWord; Set-ItemProperty $k DumpCount 6 -Type DWord
foreach ($case in @('service-5','5','20'), @('service-login','400','0','quiet'), @('portable-login','400','0','hold-com','quiet'),
                  @('service-full','150','3','quiet'), @('portable-full','150','3','hold-com','quiet')) {
  $name, $rest = $case
  $crashes = 0
  foreach ($try in 1..3) {
    "=================== $name, try ${try}: camtest $rest"
    & $exe @rest 2>&1 | Tee-Object "$env:OUT\camtest-$name-$try.txt" | Select-Object -Last 6
    $code = $LASTEXITCODE
    "RESULT $name try $try exit = 0x{0:X8}, {1}" -f $code, (Get-Content "$env:OUT\camtest-$name-$try.txt" -Tail 1)
    if ($name -eq 'service-5') { break }
  }
}
Get-ChildItem $dumps | Format-Table Name, Length
if ($cdb) {
  $env:_NT_SYMBOL_PATH = "srv*C:\sym*https://msdl.microsoft.com/download/symbols;$env:OUT"
  foreach ($d in Get-ChildItem $dumps -Filter *.dmp | Select-Object -First 3) {
    "=================== $($d.Name)"
    & $cdb.FullName -z $d.FullName -c ".ecxr; .exr -1; .echo ==STACK; k 45; .echo ==THREADS; ~*k 12; .echo ==MODULES; lm; q" 2>&1 |
      Tee-Object "$env:OUT\$($d.BaseName).txt" | Select-String -Pattern '==STACK' -Context 14,45 | Out-String -Width 200
  }
}
New-Item C:\vcam\stop -Force | Out-Null
exit 0
