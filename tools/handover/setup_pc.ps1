# The office PC's side of an account hand-over (docs/account-handover.md, part A).
# Run it signed in to Windows as the NEW account, in a normal PowerShell window:
#
#     powershell -ExecutionPolicy Bypass -File setup_pc.ps1
#
# (from a fresh PC, download this one file first -- it clones the repo itself).
# Safe to run again: every step checks before it acts. Needs no admin rights,
# which a GPLRINC domain account doesn't have: everything goes in per-user.
# It asks for the Supabase key and the HotSOS password itself -- never put
# them in this file (the repo is public).

$ErrorActionPreference = 'Stop'
$repo = Join-Path $HOME 'Projects\BGV-Scheduling'
function Step($t) { Write-Host "`n== $t" -ForegroundColor Cyan }
function Refresh-Path { $env:Path = [Environment]::GetEnvironmentVariable('Path','Machine') + ';' + [Environment]::GetEnvironmentVariable('Path','User') }

Step '1. Git, GitHub CLI, Python 3.12 (per-user installs)'
foreach ($id in 'Git.Git', 'GitHub.cli', 'Python.Python.3.12') {
    $have = winget list --id $id -e --disable-interactivity 2>$null | Select-String $id
    if ($have) { "   $id already installed" }
    else { winget install --id $id -e --scope user --silent --accept-package-agreements --accept-source-agreements --disable-interactivity | Select-Object -Last 1 }
}
Refresh-Path

Step '2. The repo'
if (-not (Test-Path "$repo\.git")) {
    New-Item -ItemType Directory -Force (Split-Path $repo) | Out-Null
    git clone https://github.com/hari-94/BGV-Scheduling.git $repo
} else { git -C $repo pull --ff-only }
Set-Location $repo

Step '3. Python environment (.venv)'
if (-not (Test-Path '.venv\Scripts\python.exe')) {
    $py = Join-Path $env:LOCALAPPDATA 'Programs\Python\Python312\python.exe'
    & $py -m venv .venv
}
.\.venv\Scripts\python -m pip install --upgrade pip -q
.\.venv\Scripts\python -m pip install -r requirements.txt -r requirements-agent.txt -q

Step '4. OR-Tools runtime (the VC++ redistributable needs admin; copy its DLLs instead)'
.\.venv\Scripts\python -c "from ortools.sat.python import cp_model" 2>$null
if ($LASTEXITCODE -ne 0) {
    .\.venv\Scripts\python -m pip install msvc-runtime -q
    $libs = '.venv\Lib\site-packages\ortools\.libs'
    # only msvc-runtime's own DLLs (the venv's top folder) and Python's vcruntime --
    # never the hashed msvcp140-<hash>.dll copies other packages carry
    Get-ChildItem .venv -Filter *.dll -File | Copy-Item -Destination $libs -Force
    Get-ChildItem .venv\Scripts -Filter 'vcruntime140*.dll' -File | Copy-Item -Destination $libs -Force
}
.\.venv\Scripts\python -c "from ortools.sat.python import cp_model; m=cp_model.CpModel(); x=m.NewIntVar(0,5,'x'); m.Maximize(x); print('   ortools OK:', cp_model.CpSolver().Solve(m)==cp_model.OPTIMAL)"

Step '5. Supabase secrets (.streamlit/secrets.toml, gitignored)'
if (-not (Test-Path '.streamlit\secrets.toml')) {
    $url = Read-Host 'SUPABASE_URL (Streamlit Cloud > app > Settings > Secrets)'
    $key = Read-Host 'SUPABASE_KEY (the publishable key)'
    New-Item -ItemType Directory -Force .streamlit | Out-Null
    "SUPABASE_URL = `"$url`"`nSUPABASE_KEY = `"$key`"`n" | Out-File -Encoding utf8 .streamlit\secrets.toml
} else { '   already there' }
.\.venv\Scripts\python -c "import db; print('   Supabase OK:', db._load_key('hotsos_agent_heartbeat') is not None)"

Step '6. OneDrive: the two synced folders the agent reads and writes'
$od = Join-Path $HOME 'Breckenridge Grand Vacations'
foreach ($f in 'ENG & RQS - GC8 Inspections', 'ENG & RQS - Schedules') {
    if (Test-Path (Join-Path $od $f)) { "   $f synced" }
    else { Write-Host "   $f NOT synced: sign in to OneDrive, open https://grandtimber.sharepoint.com/sites/GC8HSKP > Documents > Office > $($f -replace 'ENG & RQS - ','') > Sync, wait for it, run this again." -ForegroundColor Yellow }
}

Step '7. HotSOS login and workbook paths (~/.bgv-agent/agent.json; password to Credential Manager)'
if (-not (Test-Path "$HOME\.bgv-agent\agent.json")) { .\.venv\Scripts\python hotsos_agent.py setup }
else { '   agent.json already there (run ".venv\Scripts\python hotsos_agent.py setup" to change it)' }

Step '8. Microsoft 365 sign-in for the agent (its own Chrome profile)'
if (-not (Test-Path "$HOME\.bgv-agent\pa-browser\Default\Cookies") -and -not (Test-Path "$HOME\.bgv-agent\pa-browser\Default\Network\Cookies")) {
    Write-Host '   A Chrome window opens: sign in as the new account, tick "stay signed in", then CLOSE the window.' -ForegroundColor Yellow
    & .\signin_sharepoint.bat
    Read-Host '   Press Enter once you have closed that window'
} else { '   profile already signed in once' }

Step '9. Start at sign-in (Startup folder: Task Scheduler needs admin)'
$lnk = Join-Path ([Environment]::GetFolderPath('Startup')) 'BGV HotSOS Agent.lnk'
if (-not (Test-Path $lnk)) {
    $s = (New-Object -ComObject WScript.Shell).CreateShortcut($lnk)
    $s.TargetPath = "$repo\.venv\Scripts\pythonw.exe"; $s.Arguments = 'hotsos_agent.py run'
    $s.WorkingDirectory = $repo; $s.WindowStyle = 7
    $s.Description = 'BGV office agent - logs to %USERPROFILE%\.bgv-agent\agent.log'
    $s.Save(); "   created $lnk"
} else { '   already there' }

Write-Host "`nDone. Restart the PC (it also ends the old account's session), sign in, and wait a minute:" -ForegroundColor Green
Write-Host '   do NOT start the agent by hand -- Windows starts it about a minute after sign-in.'
Write-Host '   Then carry on with docs\account-handover.md part B (Power Automate).'
