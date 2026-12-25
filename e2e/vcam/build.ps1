$ErrorActionPreference = 'Stop'
$vs = & "${env:ProgramFiles(x86)}\Microsoft Visual Studio\Installer\vswhere.exe" -latest -products * -property installationPath
"Visual Studio: $vs"
$ts = if (Test-Path "$vs\MSBuild\Microsoft\VC\v180") { 'v145' } else { 'v143' }
nuget restore vcam\VCamSample.sln -SolutionDirectory vcam | Select-Object -Last 3
$msb = Get-ChildItem "$vs\MSBuild\Current\Bin\MSBuild.exe" | Select-Object -First 1
& $msb.FullName vcam\VCamSampleSource\VCamSampleSource.vcxproj /p:Configuration=Release "/p:Platform=$env:PLAT" "/p:PlatformToolset=$ts" "/p:SolutionDir=$PWD\vcam\" /m /v:m | Select-Object -Last 12
$dll = Get-ChildItem vcam -Recurse -Filter VCamSampleSource.dll | Select-Object -First 1
if (!$dll) { throw 'the camera source was not built' }
# The Frame Server services (Local Service, Local System) load it: a folder they can read.
New-Item -ItemType Directory -Force C:\vcam | Out-Null
Copy-Item $dll.FullName C:\vcam\
icacls C:\vcam /grant '*S-1-1-0:(OI)(CI)RX' | Out-Null
$arch = if ($env:PLAT -eq 'ARM64') { 'arm64' } else { 'x64' }
cmd /c "`"$vs\VC\Auxiliary\Build\vcvarsall.bat`" $arch && cl /nologo /EHsc /std:c++17 /DUNICODE /D_UNICODE e2e\vcam\start.cpp /Fe:C:\vcam\start.exe /Fo:C:\vcam\ " | Select-Object -Last 6
if (!(Test-Path C:\vcam\start.exe)) { throw 'start.exe was not built' }
$p = Start-Process regsvr32 -ArgumentList '/s','C:\vcam\VCamSampleSource.dll' -Wait -PassThru
"regsvr32 exit $($p.ExitCode)"
Get-ChildItem C:\vcam | Format-Table Name, Length
