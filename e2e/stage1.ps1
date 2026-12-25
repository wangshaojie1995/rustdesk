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
foreach ($case in @('service','5','20'), @('portable','5','20','hold-com')) {
  $name, $rest = $case
  "=================== $name case: camtest $rest"
  & $exe @rest 2>&1 | Tee-Object "$env:OUT\camtest-$name.txt"
  "RESULT $name exit = 0x{0:X8}" -f ($LASTEXITCODE)
}
if ($cdb) {
  '=================== service case under cdb'
  $env:_NT_SYMBOL_PATH = "srv*C:\sym*https://msdl.microsoft.com/download/symbols;$env:OUT"
  $c = '.lines -e; sxd ld; g; .echo ==STOPPED; .lastevent; r; .exr -1; .echo ==STACK; k 40; .echo ==MODULES; lmu; .echo ==UNLOADED; lm o; q'
  & $cdb.FullName -c "sxe -c `"`" av; g; .echo ==STOPPED; .lastevent; .exr -1; r; .echo ==STACK; k 45; .echo ==MODULES; lm; q" $exe 5 20 2>&1 |
    Tee-Object "$env:OUT\cdb-service.txt" | Select-Object -Last 160
}
New-Item C:\vcam\stop -Force | Out-Null
exit 0
