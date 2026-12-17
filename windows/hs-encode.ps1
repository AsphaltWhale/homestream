# Homestream installer helper: re-encode raw files written by NSIS FileWrite
# (system ANSI codepage) into UTF-8 without BOM.
#
# Why: NSIS FileWrite always writes the system ANSI codepage, but WinSW's XML
# parser and the server's JSON reader expect UTF-8. Any non-ASCII content (the
# Russian service description, Cyrillic install paths, passwords) then produces
# bytes that are invalid UTF-8 and WinSW refuses to load the config (exit -1,
# "Не удалось зарегистрировать службу").
#
# Usage: powershell.exe -NoProfile -ExecutionPolicy Bypass -File hs-encode.ps1
#        <raw1> <dest1> [<raw2> <dest2> ...]
#
# Reading with [Text.Encoding]::Default (the machine's ANSI codepage) matches
# exactly what FileWrite wrote, so the round-trip is correct on every locale.
# ASCII-only script: safe for Windows PowerShell 5.1 without a BOM.

$ErrorActionPreference = "Stop"
try {
    if ($args.Count -lt 2 -or ($args.Count % 2) -ne 0) {
        throw "usage: hs-encode.ps1 <raw> <dest> [<raw> <dest> ...]"
    }
    for ($i = 0; $i -lt $args.Count; $i += 2) {
        $raw  = [string]$args[$i]
        $dest = [string]$args[$i + 1]
        $text = [IO.File]::ReadAllText($raw, [Text.Encoding]::Default)
        [IO.File]::WriteAllText($dest, $text, (New-Object Text.UTF8Encoding($false)))
    }
    exit 0
}
catch {
    [Console]::Error.WriteLine($_.Exception.Message)
    exit 1
}
