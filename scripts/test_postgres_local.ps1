[CmdletBinding()]
param(
 [ValidateSet('Run','Start','Test','Stop')][string]$Mode='Run',
 [string]$SessionPath='',
 [int]$Port=55432
)
$ErrorActionPreference='Stop'
$workspace=[IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
$toolRoot=[IO.Path]::GetFullPath((Join-Path $workspace '.tools/postgresql'))
$bin=Join-Path $toolRoot 'pgsql/bin'
$python=Join-Path $workspace '.venv/Scripts/python.exe'
function Assert-Owned([string]$Path){
 $resolved=[IO.Path]::GetFullPath($Path)
 if(-not $resolved.StartsWith($toolRoot+[IO.Path]::DirectorySeparatorChar,[StringComparison]::OrdinalIgnoreCase)){throw 'Path is outside owned PostgreSQL tools directory'}
 return $resolved
}
function Load-Session {
 if(-not $SessionPath){throw 'SessionPath is required for Test/Stop'}
 $sessionFile=Assert-Owned $SessionPath
 $script:session=Get-Content -LiteralPath $sessionFile -Raw | ConvertFrom-Json
 $script:data=Assert-Owned $session.data
 if($session.bin -ne $bin){throw 'Session belongs to a different PostgreSQL distribution'}
}
function Stop-Owned {
 if(Test-Path -LiteralPath (Join-Path $data 'postmaster.pid')){
  $serverIdentity=[int](Get-Content -LiteralPath (Join-Path $data 'postmaster.pid') -TotalCount 1)
  if($serverIdentity -ne $session.server_pid){throw 'Server PID changed; refusing to stop'}
  $ownedProcess=Get-Process -Id $serverIdentity -ErrorAction Stop
  if($ownedProcess.Path -ne (Join-Path $bin 'postgres.exe')){throw 'Unexpected server executable; refusing to stop'}
  & (Join-Path $bin 'pg_ctl.exe') stop -D $data -m fast -w -t 30
  if($LASTEXITCODE -ne 0){throw 'Owned PostgreSQL shutdown failed'}
 }
 Write-Host 'Owned PostgreSQL server stopped; data and logs preserved.'
}
if($Mode -in @('Run','Start')){
 if(-not(Test-Path -LiteralPath (Join-Path $bin 'postgres.exe'))){throw 'Portable PostgreSQL binaries absent; read docs/postgres-local-validation.md'}
 if($Port -lt 1024 -or $Port -gt 65535){throw 'Invalid local test port'}
 $probe=[Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback,$Port)
 try{$probe.Start()}finally{$probe.Stop()}
 $runRoot=Assert-Owned (Join-Path $toolRoot ('runs/'+[guid]::NewGuid().ToString('N')))
 New-Item -ItemType Directory -Path $runRoot | Out-Null
 $data=Join-Path $runRoot 'data'
 $password=[guid]::NewGuid().ToString('N')
 $passwordFile=Join-Path $runRoot 'test-password.txt'
 [IO.File]::WriteAllText($passwordFile,$password,[Text.UTF8Encoding]::new($false))
 try{
  & (Join-Path $bin 'initdb.exe') -D $data -U slimteam_test -E UTF8 --locale=C --auth-host=scram-sha-256 --auth-local=scram-sha-256 --pwfile=$passwordFile > (Join-Path $runRoot 'init.log') 2>&1
  if($LASTEXITCODE -ne 0){throw 'initdb failed; see owned init.log'}
 }finally{Remove-Item -LiteralPath $passwordFile -ErrorAction SilentlyContinue}
 $options="-h 127.0.0.1 -p $Port"
 $ctl=Start-Process -FilePath (Join-Path $bin 'pg_ctl.exe') -ArgumentList @('start','-D',('"'+$data+'"'),'-l',('"'+(Join-Path $runRoot 'server.log')+'"'),'-o',('"'+$options+'"'),'-w','-t','30') -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $runRoot 'start.log') -RedirectStandardError (Join-Path $runRoot 'start-error.log')
 # Start-Process -Wait waits for the detached postgres child on Windows.
 # WaitForExit observes only pg_ctl, whose own readiness wait is bounded.
 if(-not $ctl.WaitForExit(45000)){throw 'pg_ctl did not finish within 45 seconds; inspect owned data/logs'}
 if(-not(Test-Path -LiteralPath (Join-Path $data 'postmaster.pid'))){throw 'Owned PostgreSQL start failed; see start/server logs'}
 & (Join-Path $bin 'pg_isready.exe') -h 127.0.0.1 -p $Port -t 5
 if($LASTEXITCODE -ne 0){throw 'Owned PostgreSQL did not report readiness'}
 $serverIdentity=[int](Get-Content -LiteralPath (Join-Path $data 'postmaster.pid') -TotalCount 1)
 $session=@{data=$data;bin=$bin;port=$Port;server_pid=$serverIdentity;password=$password}
 $SessionPath=Join-Path $runRoot 'session.json'
 $session | ConvertTo-Json | Set-Content -LiteralPath $SessionPath -Encoding utf8
 Write-Host "Owned server PID=$serverIdentity; loopback port=$Port; data=$data; session=$SessionPath"
}
else {Load-Session}
if($Mode -eq 'Start'){return}
if($Mode -eq 'Stop'){Stop-Owned;return}
$previousUrl=$env:TEST_DATABASE_URL
try{
 $env:TEST_DATABASE_URL="postgresql+psycopg://slimteam_test:$($session.password)@127.0.0.1:$($session.port)/postgres"
 Push-Location $workspace
 try{
  & $python -m pytest tests/test_postgres.py -q -p no:cacheprovider
  $testExit=$LASTEXITCODE
  if($testExit -eq 0){& $python -m scripts.check_postgres_roundtrip; $testExit=$LASTEXITCODE}
 }finally{Pop-Location}
 if($testExit -ne 0){throw "PostgreSQL tests failed ($testExit)"}
}finally{
 $env:TEST_DATABASE_URL=$previousUrl
 if($Mode -eq 'Run'){Stop-Owned}
}
