$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$target = Join-Path $projectRoot 'EXE\symble-foot print-auto-20261203\symble-foot print-auto.exe'
$oldTarget = Join-Path $projectRoot 'EXE\CadenceAssistant-20261126\CadenceAssistant.exe'
$desktop = [Environment]::GetFolderPath('Desktop')
if (!(Test-Path -LiteralPath $target -PathType Leaf)) { throw 'New executable is missing' }
if (!(Test-Path -LiteralPath $desktop -PathType Container)) { throw 'Desktop folder is unavailable' }

$shell = New-Object -ComObject WScript.Shell
$shortcutPath = Join-Path $desktop 'symble-foot print-auto.lnk'
$shortcut = $shell.CreateShortcut($shortcutPath)
if ((Test-Path -LiteralPath $shortcutPath) -and $shortcut.TargetPath -ne $target) {
    throw 'The new shortcut name is already in use by a different program'
}
$shortcut.TargetPath = $target
$shortcut.WorkingDirectory = Split-Path -Parent $target
$shortcut.Arguments = ''
$shortcut.Description = 'symble-foot print-auto'
$shortcut.IconLocation = "$target,0"
$shortcut.Save()
$verified = $shell.CreateShortcut($shortcutPath)
if ($verified.TargetPath -ne $target -or $verified.WorkingDirectory -ne (Split-Path -Parent $target)) {
    throw 'Shortcut verification failed'
}

$oldShortcut = Join-Path $desktop 'Cadence器件助手-最新版.lnk'
if ((Test-Path -LiteralPath $oldShortcut -PathType Leaf) -and $shell.CreateShortcut($oldShortcut).TargetPath -eq $oldTarget) {
    $backup = Join-Path $PSScriptRoot ('previous-shortcut-' + [guid]::NewGuid().ToString('N') + '.lnk')
    Move-Item -LiteralPath $oldShortcut -Destination $backup
}
Write-Output $shortcutPath
