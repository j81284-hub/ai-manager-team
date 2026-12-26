# Checks that the tools needed for phase 1 are on PATH.
# It only reports; it does not install or change anything.
# ASCII-only on purpose so Windows PowerShell 5.1 reads it correctly.

$tools = @(
    @{ Name = "git";    Hint = "winget install Git.Git" },
    @{ Name = "python"; Hint = "winget install Python.Python.3.12" },
    @{ Name = "node";   Hint = "winget install OpenJS.NodeJS.LTS" },
    @{ Name = "gh";     Hint = "winget install GitHub.cli   then: gh auth login" },
    @{ Name = "codex";  Hint = "npm install -g @openai/codex   then: codex login" },
    @{ Name = "agy";    Hint = "see the official Antigravity CLI install page; if 'agy' is not found afterwards, add its install folder to PATH and reopen the terminal" }
)

$missing = 0
foreach ($t in $tools) {
    $cmd = Get-Command $t.Name -ErrorAction SilentlyContinue
    if ($cmd) {
        Write-Host ("[ OK ]    {0,-7} {1}" -f $t.Name, $cmd.Source) -ForegroundColor Green
    }
    else {
        $missing++
        Write-Host ("[MISSING] {0,-7} install: {1}" -f $t.Name, $t.Hint) -ForegroundColor Yellow
    }
}

Write-Host ""
if ($missing -eq 0) {
    Write-Host "All tools found. Next: git config core.hooksPath scripts/hooks" -ForegroundColor Green
}
else {
    Write-Host ("{0} tool(s) missing. Install them, reopen the terminal, and run this again." -f $missing) -ForegroundColor Yellow
}
