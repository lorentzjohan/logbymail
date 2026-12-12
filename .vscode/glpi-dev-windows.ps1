# Resolve Python on Windows, preferring normal installations to application bundles.
$taskArgs = @($args)
$scriptPath = Join-Path $PSScriptRoot 'glpi-dev.py'
$versionCheck = 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)'
$candidates = @(
    foreach ($name in @('py.exe', 'python.exe', 'python3.exe')) {
        Get-Command -Name $name -CommandType Application -All -ErrorAction SilentlyContinue
    }
)
$candidates = @($candidates | Where-Object { $_.Source -notmatch '\\Inkscape\\' }) + @($candidates | Where-Object { $_.Source -match '\\Inkscape\\' })
foreach ($application in $candidates) {
    $prefix = @()
    if ($application.Name -eq 'py.exe') { $prefix = @('-3') }
    & $application.Source @prefix -c $versionCheck 2>$null
    if ($LASTEXITCODE -ne 0) { continue }
    Write-Host "Python: $($application.Source)"
    & $application.Source @prefix $scriptPath @taskArgs
    exit $LASTEXITCODE
}
[Console]::Error.WriteLine('Python 3.9+ not found. Install Python, add it to PATH, then restart VS Code completely. Test: py -3 --version or python --version.')
exit 1
