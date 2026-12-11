<#
.SYNOPSIS
    Flexera Automation Credential Key Rotation Wizard.

.DESCRIPTION
    Walks the user through replacing the key (refresh token) stored in their
    Flexera automation credentials (those tagged provider=flexera) with a newly
    generated one. This is the PowerShell version of
    rotate_flexera_credentials.py and behaves the same way. It uses only what
    ships with Windows PowerShell 5.1 (also works in PowerShell 7+).

.PARAMETER NoColor
    Turn off colors (the NO_COLOR environment variable is also honored).

.PARAMETER Ascii
    Use plain ASCII characters instead of box-drawing and symbol characters.

.PARAMETER DebugTrace
    Print a full error trace if something unexpected happens.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\rotate_flexera_credentials.ps1
#>
param(
    [switch]$NoColor,
    [switch]$Ascii,
    [switch]$DebugTrace
)

$ErrorActionPreference = 'Stop'

# ----------------------------------------------------------------------------
# Constants
# ----------------------------------------------------------------------------

$ZONES = @(
    @{ name = 'North America'; login = 'login.flexera.com'; api = 'api.flexera.com'; app = 'app.flexera.com' },
    @{ name = 'Europe'; login = 'login.flexera.eu'; api = 'api.flexera.eu'; app = 'app.flexera.eu' },
    @{ name = 'Asia Pacific'; login = 'login.flexera.au'; api = 'api.flexera.au'; app = 'app.flexera.au' }
)

$RequestTimeout = 30
$MaxRetries = 3
$TokenDocUrl = 'https://docs.flexera.com/flexera-one/flexera-api/working-with-the-flexera-one-api/generating-a-refresh-token'

# Exceptions plus a helper that turns on ANSI colors in the Windows console.
if (-not ('ApiError' -as [type])) {
    Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;

public class ApiError : Exception {
    public int Status;
    public ApiError(int status, string message) : base(message) { Status = status; }
}

public class UserQuit : Exception {
    public UserQuit() : base("quit") { }
}

public static class FlexeraConsole {
    [DllImport("kernel32.dll")] static extern IntPtr GetStdHandle(int handle);
    [DllImport("kernel32.dll")] static extern bool GetConsoleMode(IntPtr handle, out uint mode);
    [DllImport("kernel32.dll")] static extern bool SetConsoleMode(IntPtr handle, uint mode);

    public static bool EnableVt() {
        IntPtr handle = GetStdHandle(-11);
        uint mode;
        if (!GetConsoleMode(handle, out mode)) return false;
        return SetConsoleMode(handle, mode | 0x0004);
    }
}
'@
}

# Older Windows PowerShell defaults to outdated TLS settings.
try {
    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]3072
} catch { }
[Net.ServicePointManager]::DefaultConnectionLimit = 16
[Net.ServicePointManager]::Expect100Continue = $false

# ----------------------------------------------------------------------------
# Terminal styling
# ----------------------------------------------------------------------------

$IsWindowsOS = ($env:OS -eq 'Windows_NT')

function Test-ColorSupport {
    if ($NoColor -or $env:NO_COLOR -or $env:TERM -eq 'dumb') { return $false }
    try { if ([Console]::IsOutputRedirected) { return $false } } catch { return $false }
    if ($IsWindowsOS) {
        try { return [FlexeraConsole]::EnableVt() } catch { return $false }
    }
    return $true
}

function Test-UnicodeSupport {
    if ($Ascii) { return $false }
    $modern = (-not $IsWindowsOS) -or $env:WT_SESSION -or $env:TERM_PROGRAM -or ($PSVersionTable.PSVersion.Major -ge 7)
    if (-not $modern) { return $false }
    try {
        [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
        return $true
    } catch { return $false }
}

$UseColor = Test-ColorSupport
$UseUnicode = Test-UnicodeSupport

if ($UseUnicode) {
    $BOX = @{
        tl = [string][char]0x2554; tr = [string][char]0x2557
        bl = [string][char]0x255A; br = [string][char]0x255D
        h = [string][char]0x2550; v = [string][char]0x2551
    }
    $SYM = @{
        ok = [string][char]0x2713; fail = [string][char]0x2717
        warn = [string][char]0x26A0; dot = [string][char]0x25CF
        arrow = [string][char]0x25B6; skip = [string][char]0x2013
        work = [string][char]0x2026; full = [string][char]0x2588
        empty = [string][char]0x2591
    }
} else {
    $BOX = @{ tl = '+'; tr = '+'; bl = '+'; br = '+'; h = '='; v = '|' }
    $SYM = @{
        ok = 'OK'; fail = 'X'; warn = '!'; dot = '*'; arrow = '>'
        skip = '-'; work = '...'; full = '#'; empty = '-'
    }
}

$Esc = [string][char]27
$AnsiRe = [regex]($Esc + '\[[0-9;]*m')

function Get-AnsiCode([string]$Code) {
    if ($UseColor) { return $Esc + '[' + $Code + 'm' }
    return ''
}

$cReset = Get-AnsiCode '0'
$cBold = Get-AnsiCode '1'
$cDim = Get-AnsiCode '2'
$cRed = Get-AnsiCode '91'
$cGreen = Get-AnsiCode '92'
$cYellow = Get-AnsiCode '93'
$cBlue = Get-AnsiCode '94'
$cMagenta = Get-AnsiCode '95'
$cCyan = Get-AnsiCode '96'
$cWhite = Get-AnsiCode '97'

# Usage: Style 'text' $cBold $cCyan   (wrap in parentheses when nesting)
function Style([string]$Text) {
    if (-not $UseColor) { return $Text }
    return (-join $args) + $Text + $cReset
}

function Get-Elements([string]$Text) {
    $list = New-Object System.Collections.ArrayList
    $enum = [Globalization.StringInfo]::GetTextElementEnumerator($Text)
    while ($enum.MoveNext()) { [void]$list.Add([string]$enum.GetTextElement()) }
    return , $list.ToArray()
}

function Get-ElementWidth([string]$Element) {
    $first = $Element[0]
    if ([char]::IsHighSurrogate($first)) { return 2 }
    $category = [Globalization.CharUnicodeInfo]::GetUnicodeCategory($first)
    if ($category -eq 'NonSpacingMark' -or $category -eq 'EnclosingMark') { return 0 }
    $code = [int]$first
    if (($code -ge 0x1100 -and $code -le 0x115F) -or ($code -ge 0x2E80 -and $code -le 0xA4CF) -or
        ($code -ge 0xAC00 -and $code -le 0xD7A3) -or ($code -ge 0xF900 -and $code -le 0xFAFF) -or
        ($code -ge 0xFE30 -and $code -le 0xFE6F) -or ($code -ge 0xFF00 -and $code -le 0xFF60) -or
        ($code -ge 0xFFE0 -and $code -le 0xFFE6)) { return 2 }
    return 1
}

# Number of terminal columns the text occupies (wide characters count 2).
function Get-DisplayWidth([string]$Text) {
    if ($Text -cmatch '^[\x00-\x7F]*$') { return $Text.Length }
    $total = 0
    foreach ($element in (Get-Elements $Text)) { $total += Get-ElementWidth $element }
    return $total
}

function Get-VisibleLength([string]$Text) {
    return Get-DisplayWidth ($AnsiRe.Replace($Text, ''))
}

# Left-justify text to the given number of terminal columns.
function Format-Pad([string]$Text, [int]$Size) {
    return $Text + (' ' * [Math]::Max(0, $Size - (Get-VisibleLength $Text)))
}

# Shorten plain text to at most $Limit terminal columns.
function Format-Truncate($Text, [int]$Limit) {
    $Text = [string]$Text
    if ((Get-DisplayWidth $Text) -le $Limit) { return $Text }
    if ($UseUnicode) { $ellipsis = [string][char]0x2026 } else { $ellipsis = '...' }
    $out = ''
    foreach ($element in (Get-Elements $Text)) {
        if ((Get-DisplayWidth ($out + $element + $ellipsis)) -gt $Limit) { break }
        $out += $element
    }
    return $out + $ellipsis
}

function Get-BoxWidth {
    $cols = 80
    try { $cols = $Host.UI.RawUI.WindowSize.Width } catch { }
    if ($cols -le 0) { $cols = 80 }
    return [Math]::Max(60, [Math]::Min($cols - 2, 78))
}

# Word-wrap text to $Width columns; over-long words are broken.
function Split-Wrapped([string]$Text, [int]$Width) {
    $lines = New-Object System.Collections.ArrayList
    $current = ''
    foreach ($word in ($Text -split '\s+')) {
        if ($word -eq '') { continue }
        while ($word.Length -gt 0) {
            if ($current -ne '') { $sep = ' ' } else { $sep = '' }
            if ((Get-DisplayWidth ($current + $sep + $word)) -le $Width) {
                $current = $current + $sep + $word
                break
            }
            if ((Get-DisplayWidth $word) -gt $Width) {
                $space = $Width - (Get-DisplayWidth $current) - $sep.Length
                if ($space -ge 1) {
                    $current = $current + $sep + $word.Substring(0, $space)
                    $word = $word.Substring($space)
                }
            }
            [void]$lines.Add($current)
            $current = ''
        }
    }
    if ($current -ne '') { [void]$lines.Add($current) }
    if ($lines.Count -eq 0) { [void]$lines.Add('') }
    return , $lines.ToArray()
}

# Print lines (possibly pre-styled) inside a double-line box.
function Show-Box([string[]]$Lines, [string]$Color = $cCyan, [string]$Title = '', [switch]$Center) {
    $w = Get-BoxWidth
    $inner = $w - 4
    $h = $BOX.h
    if ($Title -ne '') {
        $label = ' ' + $Title + ' '
        $top = $BOX.tl + ($h * 2) + (Style $label $cBold $Color) + $Color
        $top += ($h * [Math]::Max(0, $w - 4 - $label.Length)) + $BOX.tr
        Write-Host ($Color + $top + $cReset)
    } else {
        Write-Host ($Color + $BOX.tl + ($h * ($w - 2)) + $BOX.tr + $cReset)
    }
    foreach ($line in $Lines) {
        if ((Get-VisibleLength $line) -gt $inner) {  # Never let a long line break the frame
            $line = Format-Truncate ($AnsiRe.Replace($line, '')) $inner
        }
        $gap = [Math]::Max(0, $inner - (Get-VisibleLength $line))
        if ($Center) {
            $left = [int][Math]::Floor($gap / 2)
            $body = (' ' * $left) + $line + (' ' * ($gap - $left))
        } else {
            $body = $line + (' ' * $gap)
        }
        Write-Host ($Color + $BOX.v + $cReset + ' ' + $body + ' ' + $Color + $BOX.v + $cReset)
    }
    Write-Host ($Color + $BOX.bl + ($h * ($w - 2)) + $BOX.br + $cReset)
}

function Get-Paragraph([string]$Text) {
    return , (Split-Wrapped $Text ((Get-BoxWidth) - 4))
}

function Write-Blank { Write-Host '' }

function Show-StepHeader([int]$Number, [int]$Total, [string]$Text) {
    Write-Blank
    $bar = Style ('STEP {0} OF {1}' -f $Number, $Total) $cBold $cWhite (Get-AnsiCode '44')
    Write-Host (' {0}  {1}' -f $bar, (Style $Text $cBold $cCyan))
    Write-Host (Style (' ' + ($BOX.h * ((Get-BoxWidth) - 2))) $cDim)
}

function Write-Info([string]$Text) {
    foreach ($line in (Split-Wrapped $Text ((Get-BoxWidth) - 4))) { Write-Host ('  ' + $line) }
}

function Write-Message([string]$Symbol, [string]$Text, [string]$Color) {
    $lines = Split-Wrapped $Text ((Get-BoxWidth) - 6)
    Write-Host ('  {0} {1}' -f (Style $Symbol $cBold $Color), (Style $lines[0] $Color))
    foreach ($line in ($lines | Select-Object -Skip 1)) {
        Write-Host ('    ' + (Style $line $Color))
    }
}

function Write-Good([string]$Text) { Write-Message $SYM.ok $Text $cGreen }
function Write-Bad([string]$Text) { Write-Message $SYM.fail $Text $cRed }
function Write-Warn([string]$Text) { Write-Message $SYM.warn $Text $cYellow }
function Write-Working([string]$Text) { Write-Message $SYM.work $Text $cMagenta }

# ----------------------------------------------------------------------------
# Prompts
# ----------------------------------------------------------------------------

function Read-Answer([string]$Prompt) {
    $label = '  {0} {1} ' -f (Style $SYM.arrow $cBold $cMagenta), (Style $Prompt $cBold)
    Write-Host $label -NoNewline
    $line = $Host.UI.ReadLine()
    if ($null -eq $line) {
        Write-Host ''
        throw (New-Object UserQuit)
    }
    return $line
}

# Reads a value without echoing it to the screen.
function Read-Secret([string]$Prompt) {
    $label = '  {0} {1} ' -f (Style $SYM.arrow $cBold $cMagenta), (Style $Prompt $cBold)
    Write-Host $label -NoNewline
    $secure = Read-Host -AsSecureString
    $pointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
    try { return [Runtime.InteropServices.Marshal]::PtrToStringBSTR($pointer) }
    finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($pointer) }
}

function Read-Confirm([string]$Prompt, [bool]$Default = $true) {
    if ($Default) { $hint = '[Y/n]' } else { $hint = '[y/N]' }
    while ($true) {
        $answer = (Read-Answer ($Prompt + ' ' + (Style $hint $cDim))).Trim().ToLower()
        if ($answer -eq '') { return $Default }
        if ($answer -eq 'y' -or $answer -eq 'yes') { return $true }
        if ($answer -eq 'n' -or $answer -eq 'no') { return $false }
        Write-Warn 'Please type y for yes or n for no.'
    }
}

# ----------------------------------------------------------------------------
# HTTP / API helpers
# ----------------------------------------------------------------------------

# Functions (and variables) that background workers need a copy of.
$WorkerFunctions = @(
    'Get-BodyMessage', 'Get-NetworkErrorDescription', 'ConvertTo-List', 'Test-NonEmpty',
    'Invoke-Http', 'New-Flexera', 'Get-FlexeraAccessToken', 'Send-FlexeraRequest',
    'Invoke-FlexeraCall', 'Test-FlexeraTag', 'Get-ProjectCredentials',
    'Get-CredentialDetails', 'Get-FriendlyError', 'Test-CanRotate',
    'Invoke-ScanProject', 'Invoke-ZoneAttempt'
)
$WorkerVariables = @('RequestTimeout', 'MaxRetries')

$WorkerScript = @'
param($Fn, $Item, $Extra)
$ErrorActionPreference = 'Stop'
try { @{ Ok = $true; Value = (& $Fn $Item @Extra) } } catch { @{ Ok = $false; Error = $_.Exception } }
'@

# Runs the named function for every item on a pool of worker threads and calls
# $OnResult(item, value, error) on this thread as each one finishes.
function Invoke-Parallel {
    param([object[]]$Items, [string]$FunctionName, [object[]]$ExtraArgs, [scriptblock]$OnResult, [int]$Workers = 6)
    if ($Items.Count -eq 0) { return }
    $iss = [System.Management.Automation.Runspaces.InitialSessionState]::CreateDefault()
    foreach ($name in $WorkerFunctions) {
        $definition = (Get-Command -Name $name -CommandType Function).Definition
        $entry = New-Object System.Management.Automation.Runspaces.SessionStateFunctionEntry($name, $definition)
        $iss.Commands.Add($entry)
    }
    foreach ($name in $WorkerVariables) {
        $value = Get-Variable -Name $name -ValueOnly
        $iss.Variables.Add((New-Object System.Management.Automation.Runspaces.SessionStateVariableEntry($name, $value, $null)))
    }
    $pool = [runspacefactory]::CreateRunspacePool(1, [Math]::Min($Workers, $Items.Count), $iss, $Host)
    $pool.Open()
    $jobs = New-Object System.Collections.ArrayList
    try {
        foreach ($item in $Items) {
            $ps = [powershell]::Create()
            $ps.RunspacePool = $pool
            [void]$ps.AddScript($WorkerScript).AddArgument($FunctionName).AddArgument($item).AddArgument($ExtraArgs)
            [void]$jobs.Add(@{ Item = $item; PS = $ps; Handle = $ps.BeginInvoke() })
        }
        while ($jobs.Count -gt 0) {
            $finished = $null
            foreach ($job in $jobs) {
                if ($job.Handle.IsCompleted) { $finished = $job; break }
            }
            if ($null -eq $finished) {
                Start-Sleep -Milliseconds 50  # Short naps keep Ctrl+C responsive
                continue
            }
            $jobs.Remove($finished)
            $output = $finished.PS.EndInvoke($finished.Handle)
            $finished.PS.Dispose()
            $result = $output[0].PSObject.BaseObject
            if ($result.Ok) { $value = $result.Value; $failure = $null }
            else { $value = $null; $failure = $result.Error }
            & $OnResult $finished.Item $value $failure
        }
    } finally {
        if ($jobs.Count -gt 0) {  # Interrupted: stop what is still running
            foreach ($job in $jobs) { try { [void]$job.PS.BeginStop($null, $null) } catch { } }
        } else {
            $pool.Close()
            $pool.Dispose()
        }
    }
}

# A JSON value that may be missing, a single item, or a list, as a list.
function ConvertTo-List($Value) {
    if ($null -ne $Value) { $Value }
}

function Test-NonEmpty($Value) {
    if ($null -eq $Value) { return $false }
    if ($Value -is [string]) { return $Value.Length -gt 0 }
    if ($Value -is [array]) { return $Value.Count -gt 0 }
    if ($Value -is [System.Management.Automation.PSCustomObject]) {
        return @($Value.PSObject.Properties).Count -gt 0
    }
    return $true
}

function Get-BodyMessage([string]$Body) {
    try {
        $data = ConvertFrom-Json $Body
        foreach ($key in @('message', 'error_description', 'error', 'detail')) {
            $text = $data.$key
            if ($text) { return [string]$text }
        }
    } catch { }
    $trimmed = ([string]$Body).Trim()
    if ($trimmed.Length -gt 200) { $trimmed = $trimmed.Substring(0, 200) }
    return $trimmed
}

function Get-NetworkErrorDescription($Err) {
    $text = [string]$Err.Message
    if ($Err -is [System.Net.WebException]) { $status = [string]$Err.Status } else { $status = '' }
    if ($status -eq 'TrustFailure' -or $text -match 'certificate|trust relationship') {
        return ("Your computer could not verify Flexera's security " +
            'certificate. This often happens on company networks that ' +
            'inspect secure traffic. Please ask your IT team for help, ' +
            'or try again from a different network.')
    }
    if ($status -eq 'Timeout' -or $text -match 'timed out|timeout') {
        return ('The connection to Flexera timed out. Please check your ' +
            'internet connection and try again.')
    }
    return ('Could not connect to Flexera ({0}). Please check your internet ' +
        'connection and any proxy settings, then try again.') -f $text
}

# Performs an HTTP request, retrying on throttling and transient errors.
# Returns @{ Status = <int>; Body = <parsed JSON or $null> }.
function Invoke-Http {
    param([string]$Method, [string]$Url, [hashtable]$Headers = @{}, [string]$Body = $null,
        [string]$ContentType = 'application/json')
    for ($attempt = 1; $attempt -le $MaxRetries; $attempt++) {
        try {
            $req = [Net.HttpWebRequest]::Create($Url)
            $req.Method = $Method
            $req.Timeout = $RequestTimeout * 1000
            $req.ReadWriteTimeout = $RequestTimeout * 1000
            $req.Accept = 'application/json'
            $req.UserAgent = 'flexera-credential-key-rotation/1.0'
            try {
                $req.Proxy = [Net.WebRequest]::GetSystemWebProxy()
                $req.Proxy.Credentials = [Net.CredentialCache]::DefaultCredentials
            } catch { }
            foreach ($key in $Headers.Keys) { $req.Headers[$key] = $Headers[$key] }
            if ($Body) {
                $bytes = [Text.Encoding]::UTF8.GetBytes($Body)
                $req.ContentType = $ContentType
                $req.ContentLength = $bytes.Length
                $stream = $req.GetRequestStream()
                try { $stream.Write($bytes, 0, $bytes.Length) } finally { $stream.Close() }
            }
            $resp = $req.GetResponse()
            try {
                $reader = New-Object System.IO.StreamReader($resp.GetResponseStream(), [Text.Encoding]::UTF8)
                $text = $reader.ReadToEnd()
                $status = [int]$resp.StatusCode
            } finally { $resp.Close() }
            $parsed = $null
            if ($text.Trim()) {
                try { $parsed = ConvertFrom-Json $text }
                catch { throw (New-Object ApiError(0, 'Received an unreadable response from Flexera')) }
            }
            return @{ Status = $status; Body = $parsed }
        } catch {
            $err = $_.Exception
            while (($err -is [System.Management.Automation.MethodInvocationException]) -and $err.InnerException) {
                $err = $err.InnerException  # Method calls wrap the real WebException
            }
            if ($err -is [ApiError]) { throw $err }
            if (($err -is [System.Net.WebException]) -and ($null -ne $err.Response)) {
                $code = [int]$err.Response.StatusCode
                $reader = New-Object System.IO.StreamReader($err.Response.GetResponseStream(), [Text.Encoding]::UTF8)
                $text = $reader.ReadToEnd()
                $retryAfter = $err.Response.Headers['Retry-After']
                $err.Response.Close()
                if (@(429, 502, 503, 504) -contains $code -and $attempt -lt $MaxRetries) {
                    $delay = 0.0
                    if (-not [double]::TryParse([string]$retryAfter, [ref]$delay)) { $delay = 2 * $attempt }
                    Start-Sleep -Seconds ([Math]::Min($delay, 30))
                    continue
                }
                throw (New-Object ApiError($code, (Get-BodyMessage $text)))
            }
            # Refused/reset connections, timeouts, and SSL problems
            $isCertificate = ($err -is [System.Net.WebException] -and [string]$err.Status -eq 'TrustFailure') -or
                ([string]$err.Message -match 'certificate|trust relationship')
            if ((-not $isCertificate) -and $attempt -lt $MaxRetries) {
                Start-Sleep -Seconds (2 * $attempt)
                continue
            }
            throw (New-Object ApiError(0, (Get-NetworkErrorDescription $err)))
        }
    }
    throw (New-Object ApiError(0, 'Request failed'))
}

# The "client" is a synchronized hashtable so worker threads can share it.
function New-Flexera($Zone) {
    return [hashtable]::Synchronized(@{
        Zone = $Zone
        RefreshToken = $null
        AccessToken = $null
        Lock = (New-Object object)
    })
}

function Get-FlexeraAccessToken($Flexera, [string]$RefreshToken) {
    $form = 'grant_type=refresh_token&refresh_token=' + [Uri]::EscapeDataString($RefreshToken)
    $response = Invoke-Http -Method 'POST' -Url ('https://{0}/oidc/token' -f $Flexera.Zone.login) `
        -Body $form -ContentType 'application/x-www-form-urlencoded'
    if ((-not $response.Body) -or (-not $response.Body.access_token)) {
        throw (New-Object ApiError(0, 'Flexera did not return an access token'))
    }
    $Flexera.RefreshToken = $RefreshToken
    $Flexera.AccessToken = [string]$response.Body.access_token
}

function Send-FlexeraRequest($Flexera, [string]$Method, [string]$Path, $Query, $Data, [string]$AccessToken) {
    $url = 'https://{0}{1}' -f $Flexera.Zone.api, $Path
    if ($Query) {
        $pairs = @()
        foreach ($key in $Query.Keys) {
            $pairs += ([Uri]::EscapeDataString($key) + '=' + [Uri]::EscapeDataString([string]$Query[$key]))
        }
        $url += '?' + ($pairs -join '&')
    }
    $json = $null
    if ($null -ne $Data) { $json = ConvertTo-Json -InputObject $Data -Depth 10 -Compress }
    $response = Invoke-Http -Method $Method -Url $url -Headers @{ Authorization = 'Bearer ' + $AccessToken } -Body $json
    return $response.Body
}

function Invoke-FlexeraCall($Flexera, [string]$Method, [string]$Path, $Query = $null, $Data = $null) {
    $used = $Flexera.AccessToken
    try {
        return Send-FlexeraRequest $Flexera $Method $Path $Query $Data $used
    } catch {
        # Access tokens only last an hour; quietly get a fresh one once.
        $err = $_.Exception
        if (-not (($err -is [ApiError]) -and $err.Status -eq 401 -and $Flexera.RefreshToken)) { throw }
    }
    [Threading.Monitor]::Enter($Flexera.Lock)
    try {
        if ($Flexera.AccessToken -eq $used) {  # Another thread may have renewed it
            Get-FlexeraAccessToken $Flexera $Flexera.RefreshToken
        }
    } finally { [Threading.Monitor]::Exit($Flexera.Lock) }
    return Send-FlexeraRequest $Flexera $Method $Path $Query $Data $Flexera.AccessToken
}

function Get-MyOrgs($Flexera) {
    $me = Invoke-FlexeraCall $Flexera 'GET' '/iam/v1/users/me'
    $orgs = Invoke-FlexeraCall $Flexera 'GET' ('/iam/v1/users/{0}/orgs' -f $me.id)
    return @(ConvertTo-List $orgs.values)
}

function Get-OrgProjects($Flexera, $OrgId) {
    $result = Invoke-FlexeraCall $Flexera 'GET' ('/iam/v1/orgs/{0}/projects' -f $OrgId)
    if (($result -is [System.Management.Automation.PSCustomObject]) -and
        ($result.PSObject.Properties.Name -contains 'values' -or $result.PSObject.Properties.Name -contains 'items')) {
        if ($result.PSObject.Properties.Name -contains 'values') { $result = $result.values } else { $result = $result.items }
    }
    return @(ConvertTo-List $result)
}

function Test-FlexeraTag($Cred) {
    foreach ($tag in (ConvertTo-List $Cred.tags)) {
        if ($tag.key -eq 'provider' -and $tag.value -eq 'flexera') { return $true }
    }
    return $false
}

# Automation credentials live at the project level; org-level and global
# credentials are intentionally never used.
function Get-ProjectCredentials($Flexera, $ProjectId) {
    $path = '/cred/v2/projects/{0}/credentials' -f $ProjectId
    try {
        $result = Invoke-FlexeraCall $Flexera 'GET' $path @{ filter = "tags.provider eq 'flexera'" }
    } catch {
        $err = $_.Exception
        if (-not (($err -is [ApiError]) -and $err.Status -eq 400)) { throw }
        $result = Invoke-FlexeraCall $Flexera 'GET' $path  # Filter rejected; filter locally
    }
    $creds = @()
    if ($result) { $creds = @(ConvertTo-List $result.values) }
    return @($creds | Where-Object { Test-FlexeraTag $_ })
}

function Get-CredentialDetails($Flexera, $ProjectId, [string]$CredId) {
    return Invoke-FlexeraCall $Flexera 'GET' ('/cred/v2/projects/{0}/credentials/oauth2/{1}' -f $ProjectId, [Uri]::EscapeDataString($CredId))
}

function Update-RefreshToken($Flexera, $ProjectId, [string]$CredId, $Details, [string]$NewToken) {
    $params = @{ token = $NewToken }
    $old = $Details.refreshTokenParams
    foreach ($key in @('scopes', 'additionalHeaders')) {
        if ($old -and (Test-NonEmpty $old.$key)) { $params[$key] = $old.$key }
    }
    # Name, description, tags, and token URL are left out of the body on
    # purpose so that they remain exactly as they are.
    $body = @{ grantType = 'refresh_token'; refreshTokenParams = $params }
    [void](Invoke-FlexeraCall $Flexera 'PATCH' ('/cred/v2/projects/{0}/credentials/oauth2/{1}' -f $ProjectId, [Uri]::EscapeDataString($CredId)) $null $body)
}

function Get-FriendlyError($Err) {
    if (-not ($Err -is [ApiError])) { return [string]$Err.Message }
    if ($Err.Status -eq 0) { return $Err.Message }
    switch ($Err.Status) {
        401 { $text = 'Flexera did not accept the token (it may be wrong or expired).' }
        403 { $text = 'Your user does not have permission to do this.' }
        404 { $text = 'Flexera could not find what we asked for.' }
        429 { $text = 'Flexera is asking us to slow down. Please try again in a minute.' }
        default { $text = 'Flexera reported a problem.' }
    }
    if ($Err.Message) { return '{0} ({1}: {2})' -f $text, $Err.Status, $Err.Message }
    return '{0} (error {1})' -f $text, $Err.Status
}

# ----------------------------------------------------------------------------
# Wizard screens
# ----------------------------------------------------------------------------

$TotalSteps = 4

function Show-Banner {
    Write-Blank
    Show-Box -Lines @(
        '',
        (Style 'FLEXERA AUTOMATION' $cBold $cCyan),
        (Style 'Credential Key Rotation Wizard' $cBold $cWhite),
        '',
        (Style 'Safely replace the key in your Flexera credentials' $cDim),
        ''
    ) -Color $cCyan -Center
    Write-Blank
    Show-Box -Lines (Get-Paragraph ('This wizard replaces the key used by your Flexera automation ' +
        'credentials with a new one. Only the key changes - names, ' +
        'descriptions, tags, and every other setting stay exactly as they ' +
        'are. Nothing is changed until you confirm. You can press Ctrl+C at ' +
        'any time to exit.')) -Color $cBlue -Title 'Welcome'
}

function Show-TokenInstructions {
    Show-StepHeader 1 $TotalSteps 'Create a new refresh token'
    $steps = @(
        'Sign in to Flexera One using the address you normally use:',
        ('Click your profile/user menu and open {0}.' -f (Style 'API Credentials' $cBold)),
        ('Choose {0}.' -f (Style 'Generate Refresh Token' $cBold)),
        ('Copy the token that is shown. {0}' -f (Style 'It is only displayed once!' $cYellow))
    )
    $lines = New-Object System.Collections.ArrayList
    for ($i = 1; $i -le $steps.Count; $i++) {
        $number = Style (' {0} ' -f $i) $cBold $cWhite (Get-AnsiCode '45')
        [void]$lines.Add(('{0}  {1}' -f $number, $steps[$i - 1]))
        if ($i -eq 1) {
            foreach ($zone in $ZONES) {
                [void]$lines.Add(('       {0} {1}' -f (Format-Pad ($zone.name + ':') 15), (Style ('https://' + $zone.app) $cCyan)))
            }
        }
        [void]$lines.Add('')
    }
    foreach ($line in (Split-Wrapped ('Detailed guide: ' + $TokenDocUrl) ((Get-BoxWidth) - 4))) {
        [void]$lines.Add((Style $line $cDim))
    }
    Show-Box -Lines $lines.ToArray() -Color $cMagenta -Title 'How to generate a token'
    Write-Blank
    Write-Info ('Flexera calls this a "refresh token". It is not the same as the ' +
        'short-lived "access token" that Flexera uses behind the scenes, ' +
        'so please generate a new refresh token as described above.')
    Write-Blank
    Write-Info ('This token will be used to sign in for this session AND saved as ' +
        'the new key in each credential you choose. Keep it safe, and do ' +
        'not delete it from Flexera afterwards or those credentials will ' +
        'stop working.')
}

function Test-LooksLikeAccessToken([string]$Token) {
    return $Token.StartsWith('eyJ') -and ([regex]::Matches($Token, '\.').Count -eq 2)
}

function Invoke-ZoneAttempt($Zone, [string]$Token) {
    $flexera = New-Flexera $Zone
    Get-FlexeraAccessToken $flexera $Token
    return $flexera
}

# Tries the token against every Flexera region; returns the client that works.
function Find-FlexeraZone([string]$Token) {
    $outcomes = @{}
    $record = {
        param($zone, $flexera, $failure)
        $outcomes[$zone.name] = @{ Flexera = $flexera; Error = $failure }
    }.GetNewClosure()
    Invoke-Parallel -Items $ZONES -FunctionName 'Invoke-ZoneAttempt' -ExtraArgs @($Token) -Workers $ZONES.Count -OnResult $record
    foreach ($zone in $ZONES) {  # Prefer regions in a stable order
        $outcome = $outcomes[$zone.name]
        if ($outcome.Flexera) { return $outcome.Flexera }
    }
    $errors = @()
    foreach ($zone in $ZONES) {
        if ($null -ne $outcomes[$zone.name].Error) { $errors += $outcomes[$zone.name].Error }
    }
    foreach ($err in $errors) {  # A connection problem is more useful than "invalid"
        if (($err -is [ApiError]) -and $err.Status -eq 0) { throw $err }
    }
    foreach ($err in $errors) {
        if ($err -is [ApiError]) { throw $err }
    }
    throw $errors[0]
}

function Read-Token {
    Write-Blank
    Write-Info ('Paste your token below. For your security, nothing will appear ' +
        'on screen as you paste - that is normal. Press Enter when done.')
    Write-Blank
    while ($true) {
        $token = (Read-Secret 'New token:').Trim()
        if (-not $token) {
            Write-Warn 'Nothing was entered. Please paste the token and press Enter.'
            continue
        }
        if ($token -match '\s') {
            Write-Warn ('That does not look like a single token (it contains spaces ' +
                'or line breaks). Please copy it again.')
            continue
        }
        if ($token.Length -gt 12) { $ending = $token.Substring($token.Length - 4) } else { $ending = '****' }
        Write-Good ('Token received (ending in {0}, {1} characters)' -f $ending, $token.Length)
        Write-Working ('Checking the token with Flexera' + $SYM.work)
        try {
            $flexera = Find-FlexeraZone $token
        } catch {
            $err = $_.Exception
            if (-not ($err -is [ApiError])) { throw }
            Write-Bad ('That token did not work. ' + (Get-FriendlyError $err))
            if ($err.Status -eq 400 -or $err.Status -eq 401) {
                if (Test-LooksLikeAccessToken $token) {
                    Write-Info ('This looks like an access token. The wizard needs ' +
                        'a refresh token instead - please follow the ' +
                        'steps above to generate one.')
                } else {
                    Write-Info ('Please check that you copied the whole token and ' +
                        'that it was generated in the last step above.')
                }
                Write-Info 'You can try again below, or press Ctrl+C to exit.'
            }
            Write-Blank
            continue
        }
        Write-Good ('Token accepted - you are signed in to the {0} region!' -f $flexera.Zone.name)
        return @{ Flexera = $flexera; Token = $token }
    }
}

# Pick an organization; long lists can be searched by name or ID.
function Select-OrgFromList($Orgs) {
    $page = 20
    $shown = @($Orgs)
    while ($true) {
        Write-Blank
        $index = 0
        foreach ($org in ($shown | Select-Object -First $page)) {
            $index++
            $position = ('[{0}]' -f $index).PadRight(5)
            Write-Host ('   {0}  {1}  {2}' -f
                (Style $position $cBold $cYellow),
                (Style (Format-Truncate $org.name ((Get-BoxWidth) - 24)) $cBold),
                (Style ('(ID {0})' -f $org.id) $cDim))
        }
        if ($shown.Count -gt $page) {
            Write-Blank
            Write-Info (('Showing the first {0} of {1}. Type part of the name to ' -f $page, $shown.Count) +
                'narrow the list.')
        }
        Write-Blank
        if ($Orgs.Count -gt $page) {
            Write-Info ('Type a number to choose, part of a name to search, or ' +
                'id: followed by an ID (for example id:6).')
        } else {
            Write-Info 'Type the number of your organization.'
        }
        $answer = (Read-Answer 'Organization:').Trim()
        $low = $answer.ToLower()
        if (@('q', 'quit', 'exit') -contains $low) { throw (New-Object UserQuit) }
        if (-not $answer) { $shown = @($Orgs); continue }
        if ($answer -match '^\d+$') {
            $limit = [Math]::Min($page, $shown.Count)
            if ([int]$answer -ge 1 -and [int]$answer -le $limit) { return $shown[[int]$answer - 1] }
            Write-Warn (('Please type a number from the list (1-{0}), or part of an ' -f $limit) +
                'organization name to search.')
            continue
        }
        if ($low.StartsWith('id:') -or $low.StartsWith('id ')) {
            $wanted = $low.Substring(3).Trim()
            $matched = @($Orgs | Where-Object { [string]$_.id -eq $wanted })
        } else {
            $matched = @($Orgs | Where-Object { ([string]$_.name).ToLower().Contains($low) })
        }
        if ($matched.Count -eq 0) {
            Write-Warn (("No organizations matched '{0}'. Press Enter to see the " -f $answer) +
                'full list again.')
            continue
        }
        $shown = $matched
    }
}

function Select-Org($Flexera) {
    Show-StepHeader 2 $TotalSteps 'Your Flexera organization'
    Write-Working ('Looking up your Flexera organizations' + $SYM.work)
    $orgs = @(Get-MyOrgs $Flexera)
    if ($orgs.Count -eq 0) {
        throw (New-Object ApiError(0, ('Your user does not belong to any organizations in ' +
            'this region. Please check that the token was generated for the ' +
            'right Flexera account.')))
    }
    $orgs = @($orgs | Sort-Object -Property @{ Expression = { ([string]$_.name).ToLower() } })
    if ($orgs.Count -eq 1) {
        $org = $orgs[0]
        Write-Good ('You have access to one organization, so that is the one that ' +
            'will be updated:')
        Show-Box -Lines @(
            (Style (Format-Truncate $org.name ((Get-BoxWidth) - 8)) $cBold $cWhite),
            (Style ('Organization ID: {0}' -f $org.id) $cDim)
        ) -Color $cGreen -Title 'Organization' -Center
        return $org
    }
    Write-Info (('You have access to {0} organizations. Which one would you like to ' -f $orgs.Count) +
        'update?')
    $org = Select-OrgFromList $orgs
    Write-Good ('Organization: {0} (ID {1})' -f $org.name, $org.id)
    return $org
}

function Format-ShortDate($Timestamp) {
    if ($Timestamp -is [datetime]) { return $Timestamp.ToUniversalTime().ToString('yyyy-MM-dd HH:mm') }
    $text = ([string]$Timestamp).Replace('T', ' ').TrimEnd('Z')
    if ($text.Length -gt 16) { $text = $text.Substring(0, 16) }
    if ($text) { return $text }
    return '-'
}

function Show-Credentials($Items) {
    $w = Get-BoxWidth
    $projW = 22
    $dateW = 16
    $numW = 4
    $nameW = ($w - 4) - $numW - $projW - $dateW - 6
    $head = '{0}  {1}  {2}  {3}' -f '#'.PadLeft($numW), (Format-Pad 'Credential' $nameW),
        (Format-Pad 'Project' $projW), (Format-Pad 'Last updated' $dateW)
    $lines = New-Object System.Collections.ArrayList
    [void]$lines.Add((Style $head $cBold $cWhite))
    [void]$lines.Add((Style ($BOX.h * ($w - 4)) $cDim))
    $i = 0
    foreach ($item in $Items) {
        $i++
        [void]$lines.Add(('{0}  {1}  {2}  {3}' -f
            (Style ([string]$i).PadLeft($numW) $cBold $cYellow),
            (Style (Format-Pad (Format-Truncate $item.Cred.name $nameW) $nameW) $cBold),
            (Style (Format-Pad (Format-Truncate $item.Project.name $projW) $projW) $cDim),
            (Format-Pad (Format-ShortDate $item.Cred.updatedAt) $dateW)))
    }
    Show-Box -Lines $lines.ToArray() -Color $cGreen -Title ('Flexera credentials found ({0})' -f $Items.Count)
}

# Parses input like 'all', '1,3', '2-4' into zero-based indexes.
# Returns @{ Error = <text or $null>; Indexes = <int[]> }.
function ConvertFrom-Selection([string]$Text, [int]$Count) {
    $Text = $Text.Trim().ToLower()
    if (@('a', 'all', '*') -contains $Text) {
        return @{ Error = $null; Indexes = @(0..($Count - 1)) }
    }
    $chosen = New-Object 'System.Collections.Generic.SortedSet[int]'
    foreach ($part in ($Text -split '[,\s]+')) {
        if ($part -eq '') { continue }
        if ($part -match '^(\d+)-(\d+)$') {
            $low = [int]$Matches[1]
            $high = [int]$Matches[2]
            if ($low -gt $high) { $low, $high = $high, $low }
            $numbers = $low..$high
        } elseif ($part -match '^\d+$') {
            $numbers = @([int]$part)
        } else {
            return @{ Error = "'$part' is not a number or a range."; Indexes = @() }
        }
        foreach ($n in $numbers) {
            if ($n -lt 1 -or $n -gt $Count) {
                return @{ Error = "$n is not in the list (choose 1-$Count)."; Indexes = @() }
            }
            [void]$chosen.Add($n - 1)
        }
    }
    if ($chosen.Count -eq 0) { return @{ Error = 'Nothing was selected.'; Indexes = @() } }
    return @{ Error = $null; Indexes = @($chosen) }
}

# Only plain refresh-token credentials can be safely rotated here.
function Test-CanRotate($Details) {
    if ($null -eq $Details -or $Details.grantType -ne 'refresh_token') { return $false }
    # A client user implies a client password, which the API never returns,
    # so updating such a credential could silently lose it.
    $params = $Details.refreshTokenParams
    return -not ($params -and $params.clientUser)
}

function Invoke-ScanProject($Project, $Flexera) {
    $found = @{ Items = (New-Object System.Collections.ArrayList); Hidden = 0; NoAccess = $false; Error = $null }
    try {
        $creds = @(Get-ProjectCredentials $Flexera $Project.id)
    } catch {
        $err = $_.Exception
        if (-not ($err -is [ApiError])) { throw }
        if ($err.Status -eq 403 -or $err.Status -eq 404) { $found.NoAccess = $true }
        else { $found.Error = Get-FriendlyError $err }
        return $found
    }
    foreach ($cred in $creds) {
        if ($cred.scheme -ne 'oauth2') { $found.Hidden++; continue }
        try {
            $details = Get-CredentialDetails $Flexera $Project.id $cred.id
        } catch {
            $err = $_.Exception
            if (-not ($err -is [ApiError])) { throw }
            $found.Error = Get-FriendlyError $err
            continue
        }
        if (Test-CanRotate $details) {
            [void]$found.Items.Add(@{ Project = $Project; Cred = $cred })
        } else {
            $found.Hidden++
        }
    }
    return $found
}

function Show-ProgressBar([int]$Done, [int]$Total) {
    try { if ([Console]::IsOutputRedirected) { return } } catch { return }
    $size = 30
    if ($Total -gt 0) { $filled = [Math]::Floor($size * $Done / $Total) } else { $filled = $size }
    $bar = (Style ($SYM.full * $filled) $cGreen) + (Style ($SYM.empty * ($size - $filled)) $cDim)
    Write-Host ("`r  {0} {1}" -f $bar, (Style ('{0} of {1} projects' -f $Done, $Total) $cDim)) -NoNewline
}

# Scans every project in the org for rotatable Flexera credentials.
function Find-Credentials($Flexera, $Org) {
    $projects = @(Get-OrgProjects $Flexera $Org.id)
    $projects = @($projects | Sort-Object -Property @{ Expression = { ([string]$_.name).ToLower() } })
    $state = @{ Done = 0; NoAccess = 0; Hidden = 0 }
    $errors = New-Object System.Collections.ArrayList
    $collected = New-Object System.Collections.ArrayList
    if ($projects.Count -gt 0) {
        Write-Working ('Checking {0} project(s) for Flexera credentials{1}' -f $projects.Count, $SYM.work)
        Show-ProgressBar 0 $projects.Count
        Invoke-Parallel -Items $projects -FunctionName 'Invoke-ScanProject' -ExtraArgs @($Flexera) -OnResult {
            param($project, $found, $failure)
            $state.Done++
            Show-ProgressBar $state.Done $projects.Count
            if ($null -ne $failure) {
                [void]$errors.Add(('{0}: {1}' -f $project.name, (Get-FriendlyError $failure)))
                return
            }
            foreach ($item in $found.Items) { [void]$collected.Add($item) }
            $state.Hidden += $found.Hidden
            if ($found.NoAccess) { $state.NoAccess++ }
            if ($found.Error) { [void]$errors.Add(('{0}: {1}' -f $project.name, $found.Error)) }
        }
        try { if (-not [Console]::IsOutputRedirected) { Write-Host '' } } catch { }
    }
    $sorted = @($collected | Sort-Object -Property @{ Expression = { ([string]$_.Project.name).ToLower() } },
        @{ Expression = { ([string]$_.Cred.name).ToLower() } })
    return @{
        Items = $sorted
        Stats = @{ NoAccess = $state.NoAccess; Hidden = $state.Hidden; Errors = @($errors) }
    }
}

function Show-ScanExplanation($Stats) {
    if ($Stats.NoAccess) {
        Write-Info (('{0} project(s) were skipped because your user does not have ' -f $Stats.NoAccess) +
            'access to their credentials.')
    }
    if ($Stats.Hidden) {
        Write-Info (('{0} other Flexera credential(s) are not shown because they are ' -f $Stats.Hidden) +
            'not refresh-token credentials (for example, service account ' +
            'credentials), so this wizard cannot rotate them.')
    }
    foreach ($message in $Stats.Errors) {
        Write-Warn ('Some credentials could not be checked - ' + $message)
    }
}

# Returns the selected items (an empty list if there is nothing to update).
function Select-Credentials($Flexera, $Org) {
    Show-StepHeader 3 $TotalSteps 'Choose which credentials to update'
    $scan = Find-Credentials $Flexera $Org
    $items = @($scan.Items)
    $stats = $scan.Stats
    Write-Blank
    if ($items.Count -eq 0) {
        Show-Box -Lines (Get-Paragraph (('No updatable credentials with the tag provider=flexera were ' +
            "found in any project of organization '{0}'. Nothing to do!") -f $Org.name)) `
            -Color $cYellow -Title 'Nothing to update'
        Write-Blank
        Show-ScanExplanation $stats
        return @()
    }
    Show-Credentials $items
    Write-Blank
    Show-ScanExplanation $stats
    if ($stats.NoAccess -or $stats.Hidden -or $stats.Errors.Count) { Write-Blank }
    Write-Info (('Type {0} to update everything, or list the numbers you want ' -f (Style 'all' $cBold $cYellow)) +
        ('(for example {0} or {1}). Type {2} to exit.' -f (Style '1,3' $cBold $cYellow),
        (Style '2-4' $cBold $cYellow), (Style 'q' $cBold $cYellow)))
    Write-Blank
    while ($true) {
        $answer = Read-Answer 'Credentials to update:'
        if (@('q', 'quit', 'exit') -contains $answer.Trim().ToLower()) { throw (New-Object UserQuit) }
        $selection = ConvertFrom-Selection $answer $items.Count
        if ($selection.Error) {
            Write-Warn ($selection.Error + ' Please try again.')
            continue
        }
        return @($selection.Indexes | ForEach-Object { $items[$_] })
    }
}

# Everything about a credential except the key itself.
function Get-SettingsSnapshot($Details) {
    $params = [ordered]@{}
    if ($Details.refreshTokenParams) {
        foreach ($prop in ($Details.refreshTokenParams.PSObject.Properties | Sort-Object -Property Name)) {
            if ($prop.Name -ne 'token') { $params[$prop.Name] = $prop.Value }
        }
    }
    $tagList = @(ConvertTo-List $Details.tags)
    $tags = @($tagList | ForEach-Object { '{0}={1}' -f $_.key, $_.value } | Sort-Object)
    return ConvertTo-Json -Depth 10 -Compress -InputObject ([ordered]@{
        name = $Details.name
        description = $Details.description
        grantType = $Details.grantType
        tokenUrl = $Details.tokenUrl
        tags = $tags
        params = $params
    })
}

# Replaces the key in one credential and verifies nothing else changed.
# Returns @{ Status = updated|check|skipped|failed; Note = <text> }.
function Invoke-RotateOne($Flexera, $Item, [string]$Token) {
    $projectId = $Item.Project.id
    $credId = $Item.Cred.id
    try {
        $before = Get-CredentialDetails $Flexera $projectId $credId
    } catch {
        $err = $_.Exception
        if (-not ($err -is [ApiError])) { throw }
        return @{ Status = 'failed'; Note = 'Could not read the credential: ' + (Get-FriendlyError $err) }
    }
    if (-not (Test-CanRotate $before)) {
        return @{ Status = 'skipped'; Note = 'It changed since it was listed and can no longer be rotated here' }
    }
    try {
        Update-RefreshToken $Flexera $projectId $credId $before $Token
    } catch {
        $err = $_.Exception
        if (-not ($err -is [ApiError])) { throw }
        return @{ Status = 'failed'; Note = 'Could not update: ' + (Get-FriendlyError $err) }
    }
    try {
        $after = Get-CredentialDetails $Flexera $projectId $credId
    } catch {
        $err = $_.Exception
        if (-not ($err -is [ApiError])) { throw }
        return @{ Status = 'check'; Note = ('The update was sent but could not be double-checked ({0}). ' -f (Get-FriendlyError $err) +
            'Please verify it in Flexera One.') }
    }
    if ((Get-SettingsSnapshot $before) -ne (Get-SettingsSnapshot $after)) {
        return @{ Status = 'check'; Note = ('The key was replaced, but some other settings look ' +
            'different afterwards. Please review it in Flexera One.') }
    }
    if ($before.updatedAt -and ([string]$before.updatedAt -eq [string]$after.updatedAt)) {
        return @{ Status = 'check'; Note = ('Flexera did not report a new update time. Please ' +
            'verify the credential in Flexera One.') }
    }
    return @{ Status = 'updated'; Note = '' }
}

# Appends one line to the run log. Never records the token.
function Write-RunLog([string]$Path, $Flexera, $Org, $Item, [string]$Status, [string]$Note) {
    try {
        if ($Note) { $suffix = ' | ' + $Note } else { $suffix = '' }
        $line = '{0} | region={1} | org={2} ({3}) | project={4} ({5}) | credential={6} ({7}) | {8}{9}' -f
            (Get-Date -Format 'yyyy-MM-ddTHH:mm:ss'), $Flexera.Zone.name, $Org.name, $Org.id,
            $Item.Project.name, $Item.Project.id, $Item.Cred.name, $Item.Cred.id, $Status, $suffix
        [IO.File]::AppendAllText($Path, $line + [Environment]::NewLine, (New-Object System.Text.UTF8Encoding($false)))
        return $true
    } catch {
        return $false
    }
}

# Returns @{ Results = <list of @{Label; Status; Note}>; LogPath = <path or $null> }.
function Invoke-Updates($Flexera, $Org, $Selected, [string]$Token) {
    Show-StepHeader 4 $TotalSteps 'Review and update'
    $inner = (Get-BoxWidth) - 12
    $lines = New-Object System.Collections.ArrayList
    [void]$lines.Add((Style 'The key will be replaced in:' $cBold))
    [void]$lines.Add('')
    foreach ($item in $Selected) {
        [void]$lines.Add(('  {0} {1}' -f (Style $SYM.dot $cGreen), (Style (Format-Truncate $item.Cred.name $inner) $cBold)))
        [void]$lines.Add(('      {0}' -f (Style (Format-Truncate ('Project: ' + $item.Project.name) $inner) $cDim)))
    }
    [void]$lines.Add('')
    [void]$lines.Add((Style (Format-Truncate ('Organization: ' + $Org.name) $inner) $cDim))
    Show-Box -Lines $lines.ToArray() -Color $cYellow -Title 'Please confirm'
    Write-Blank
    if (-not (Read-Confirm ('Go ahead and update these {0} credential(s)?' -f $Selected.Count) $false)) {
        throw (New-Object UserQuit)
    }
    Write-Blank

    $stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
    $logPath = Join-Path $HOME ('flexera-key-rotation-{0}.log' -f $stamp)
    $logOk = $true
    $results = New-Object System.Collections.ArrayList
    for ($i = 1; $i -le $Selected.Count; $i++) {
        $item = $Selected[$i - 1]
        $label = '{0} ({1})' -f $item.Cred.name, $item.Project.name
        Write-Host ('  {0} {1}' -f (Style ('[{0}/{1}]' -f $i, $Selected.Count) $cBold $cCyan),
            (Style (Format-Truncate $label ((Get-BoxWidth) - 14)) $cBold))
        try {
            $outcome = Invoke-RotateOne $Flexera $item $Token
        } catch {  # Keep going with the remaining credentials
            $outcome = @{ Status = 'failed'; Note = 'Unexpected problem: ' + $_.Exception.Message }
        }
        switch ($outcome.Status) {
            'updated' { Write-Good 'Key replaced and verified' }
            'check' { Write-Warn $outcome.Note }
            'skipped' { Write-Warn ('Skipped: ' + $outcome.Note) }
            default { Write-Bad $outcome.Note }
        }
        if (-not (Write-RunLog $logPath $Flexera $Org $item $outcome.Status $outcome.Note)) { $logOk = $false }
        [void]$results.Add(@{ Label = $label; Status = $outcome.Status; Note = $outcome.Note })
    }
    if ($logOk) { $savedPath = $logPath } else { $savedPath = $null }
    return @{ Results = @($results); LogPath = $savedPath }
}

function Show-Summary($Results, $LogPath) {
    Write-Blank
    $count = @{ updated = 0; check = 0; skipped = 0; failed = 0 }
    foreach ($result in $Results) { $count[$result.Status]++ }
    $marks = @{
        updated = (Style $SYM.ok $cBold $cGreen)
        check = (Style $SYM.warn $cBold $cYellow)
        skipped = (Style $SYM.warn $cBold $cYellow)
        failed = (Style $SYM.fail $cBold $cRed)
    }
    $lines = New-Object System.Collections.ArrayList
    foreach ($result in $Results) {
        [void]$lines.Add(('{0} {1} {2}' -f $marks[$result.Status],
            (Format-Truncate $result.Label ((Get-BoxWidth) - 20)), (Style $result.Status $cDim)))
    }
    [void]$lines.Add('')
    [void]$lines.Add(((Style ('{0} updated' -f $count.updated) $cBold $cGreen),
        (Style ('{0} to check' -f ($count.check + $count.skipped)) $cBold $cYellow),
        (Style ('{0} failed' -f $count.failed) $cBold $cRed)) -join '   ')
    $problem = $count.failed -or $count.check -or $count.skipped
    if ($count.failed) { $color = $cRed } elseif ($problem) { $color = $cYellow } else { $color = $cGreen }
    Show-Box -Lines $lines.ToArray() -Color $color -Title 'Summary'
    Write-Blank
    if ($count.updated -or $count.check) {
        Write-Info ('Remember: do NOT delete the token you just generated, as those ' +
            'credentials now depend on it. Once you are satisfied that ' +
            'everything works, you may delete your previous token in ' +
            'Flexera One.')
    }
    if ($count.failed -or $count.skipped) {
        Write-Blank
        Write-Info ('Credentials that failed or were skipped still use their ' +
            'previous key. You can run this wizard again to retry them.')
    }
    if ($LogPath) {
        Write-Blank
        Write-Info ('A record of what was done (without any keys) was saved to: ' + $LogPath)
    }
    Write-Blank
}

# Keeps a double-clicked window open until the user is done.
function Wait-BeforeExit {
    try {
        if ([Console]::IsInputRedirected -or [Console]::IsOutputRedirected) { return }
        Write-Host (Style '  Press Enter to close this window...' $cDim) -NoNewline
        [void]$Host.UI.ReadLine()
    } catch { }
}

function Show-Goodbye {
    Write-Blank
    Show-Box -Lines (Get-Paragraph ('No problem - the wizard was closed and nothing further ' +
        'was changed. Run it again whenever you are ready.')) -Color $cBlue -Title 'Goodbye'
}

function Invoke-Main {
    $code = 0
    $handled = $false
    try {
        Show-Banner
        Show-TokenInstructions
        $signedIn = Read-Token
        $flexera = $signedIn.Flexera
        $org = Select-Org $flexera
        $selected = @(Select-Credentials $flexera $org)
        if ($selected.Count -gt 0) {
            $outcome = Invoke-Updates $flexera $org $selected $signedIn.Token
            Show-Summary $outcome.Results $outcome.LogPath
            if (@($outcome.Results | Where-Object { $_.Status -eq 'failed' }).Count -gt 0) { $code = 1 }
        }
        $handled = $true
    } catch {
        $err = $_.Exception
        $handled = $true
        if ($err -is [UserQuit]) {
            Show-Goodbye
        } elseif ($err -is [ApiError]) {
            Write-Blank
            Write-Bad (Get-FriendlyError $err)
            $code = 1
        } else {  # Last resort: never show a raw error dump
            Write-Blank
            Write-Bad ('Something unexpected went wrong: ' + $err.Message)
            Write-Info ('Nothing further was changed. Please try again, and contact the ' +
                'person who gave you this tool if it keeps happening.')
            if ($DebugTrace) { Write-Host ($_ | Out-String) }
            $code = 1
        }
    } finally {
        if (-not $handled) { Show-Goodbye }  # Ctrl+C
    }
    Wait-BeforeExit
    return $code
}

# Run the wizard, unless this file was dot-sourced (for example, to test it).
if ($MyInvocation.InvocationName -ne '.') {
    exit (Invoke-Main)
}
