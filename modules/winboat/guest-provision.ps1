# Applies the guest apps and registry values of a Nacre manifest, for Windows
# PowerShell 5.1. WinBoat's install.bat runs it once during a new Windows
# installation, in the elevated session of the installed user, before the
# guest server starts. Run it again by hand to repeat the entries that are
# not present.
#
# Each app installer downloads over HTTPS, passes its verification and runs
# inside its own job object, with the command line of an interactive start.
# The result directory receives result.json and provision.log. The exit
# status is 0 only when no entry failed and result.json is saved.
param(
    [Parameter(Mandatory = $true)][string]$ManifestPath,
    [Parameter(Mandatory = $true)][string]$ResultDirectory,
    # Seconds for the whole transfer of one installer file.
    [ValidateRange(1, 86400)][int]$DownloadTimeout = 600,
    # Seconds until the installer process exits.
    [ValidateRange(1, 86400)][int]$InstallerTimeout = 1200,
    # Seconds until the installed path exists after the installer exits.
    [ValidateRange(0, 86400)][int]$InstalledTimeout = 120
)

Set-StrictMode -Version 2.0
$ErrorActionPreference = 'Stop'

$SchemaVersion = 1
$Utf8 = New-Object System.Text.UTF8Encoding $false
$RegistryTypes = @('dword', 'qword', 'string', 'expandString', 'multiString')
$RegistryKinds = @{
    dword = [Microsoft.Win32.RegistryValueKind]::DWord
    qword = [Microsoft.Win32.RegistryValueKind]::QWord
    string = [Microsoft.Win32.RegistryValueKind]::String
    expandString = [Microsoft.Win32.RegistryValueKind]::ExpandString
    multiString = [Microsoft.Win32.RegistryValueKind]::MultiString
}

$JobSource = @'
using System;
using System.ComponentModel;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;

// An installer process inside its own job object. The process starts
// suspended and joins the job before it runs, so each descendant belongs to
// the job. The job has no kill-on-close limit: the processes of a successful
// installer continue after the handle closes.
public sealed class NixConfigInstallerJob : IDisposable {
    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
    private struct StartupInfo {
        public int cb;
        public string lpReserved, lpDesktop, lpTitle;
        public int dwX, dwY, dwXSize, dwYSize, dwXCountChars, dwYCountChars, dwFillAttribute, dwFlags;
        public short wShowWindow, cbReserved2;
        public IntPtr lpReserved2, hStdInput, hStdOutput, hStdError;
    }

    [StructLayout(LayoutKind.Sequential)]
    private struct ProcessInformation {
        public IntPtr hProcess, hThread;
        public int dwProcessId, dwThreadId;
    }

    [StructLayout(LayoutKind.Sequential)]
    private struct BasicAccounting {
        public long TotalUserTime, TotalKernelTime, ThisPeriodTotalUserTime, ThisPeriodTotalKernelTime;
        public uint TotalPageFaultCount, TotalProcesses, ActiveProcesses, TotalTerminatedProcesses;
    }

    private const uint CreateSuspended = 0x00000004;
    private const int JobObjectBasicAccountingInformation = 1;
    private const int JobObjectBasicProcessIdList = 3;
    private const uint Synchronize = 0x00100000;

    [DllImport("kernel32.dll", SetLastError = true, CharSet = CharSet.Unicode)]
    private static extern IntPtr CreateJobObject(IntPtr attributes, string name);
    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern bool AssignProcessToJobObject(IntPtr job, IntPtr process);
    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern bool TerminateJobObject(IntPtr job, uint exitCode);
    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern bool QueryInformationJobObject(IntPtr job, int infoClass, out BasicAccounting info, int length, IntPtr returned);
    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern bool QueryInformationJobObject(IntPtr job, int infoClass, IntPtr info, int length, IntPtr returned);
    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern IntPtr OpenProcess(uint access, bool inherit, int id);
    [DllImport("kernel32.dll", SetLastError = true, CharSet = CharSet.Unicode)]
    private static extern bool CreateProcess(string application, StringBuilder commandLine, IntPtr processAttributes,
        IntPtr threadAttributes, bool inheritHandles, uint flags, IntPtr environment, string directory,
        ref StartupInfo startup, out ProcessInformation information);
    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern uint ResumeThread(IntPtr thread);
    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern bool TerminateProcess(IntPtr process, uint exitCode);
    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern uint WaitForSingleObject(IntPtr handle, uint milliseconds);
    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern bool GetExitCodeProcess(IntPtr process, out uint exitCode);
    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern bool CloseHandle(IntPtr handle);
    private IntPtr job;
    private IntPtr process;
    public readonly int ProcessId;

    public NixConfigInstallerJob(string file, string commandLine, string directory) {
        job = CreateJobObject(IntPtr.Zero, null);
        if (job == IntPtr.Zero) { throw new Win32Exception(); }
        StartupInfo startup = new StartupInfo();
        startup.cb = Marshal.SizeOf(typeof(StartupInfo));
        ProcessInformation information;
        if (!CreateProcess(file, new StringBuilder(commandLine), IntPtr.Zero, IntPtr.Zero, false, CreateSuspended,
                IntPtr.Zero, directory, ref startup, out information)) {
            Win32Exception error = new Win32Exception();
            CloseHandle(job);
            throw error;
        }
        process = information.hProcess;
        ProcessId = information.dwProcessId;
        if (!AssignProcessToJobObject(job, process)) {
            Win32Exception error = new Win32Exception();
            TerminateProcess(process, 1);
            CloseHandle(information.hThread);
            Dispose();
            throw error;
        }
        ResumeThread(information.hThread);
        CloseHandle(information.hThread);
    }

    // Waits for the installer process itself, not for its descendants.
    public bool WaitForExit(int milliseconds) {
        return WaitForSingleObject(process, (uint)milliseconds) == 0;
    }

    public int ExitCode {
        get {
            uint code;
            if (!GetExitCodeProcess(process, out code)) { throw new Win32Exception(); }
            return unchecked((int)code);
        }
    }

    // Opens each process of the job, so that its exit can be awaited.
    private System.Collections.Generic.List<IntPtr> OpenMembers() {
        System.Collections.Generic.List<IntPtr> handles = new System.Collections.Generic.List<IntPtr>();
        int capacity = 4096;
        int size = 2 * sizeof(uint) + capacity * IntPtr.Size;
        IntPtr buffer = Marshal.AllocHGlobal(size);
        try {
            if (!QueryInformationJobObject(job, JobObjectBasicProcessIdList, buffer, size, IntPtr.Zero)) { return handles; }
            int count = Marshal.ReadInt32(buffer, sizeof(uint));
            for (int i = 0; i < count && i < capacity; i++) {
                int id = (int)Marshal.ReadIntPtr(buffer, 2 * sizeof(uint) + i * IntPtr.Size).ToInt64();
                IntPtr handle = OpenProcess(Synchronize, false, id);
                if (handle != IntPtr.Zero) { handles.Add(handle); }
            }
        } finally { Marshal.FreeHGlobal(buffer); }
        return handles;
    }

    // Ends each process of the job. Returns true when each process has
    // exited and none is active within the time.
    public bool Terminate(int milliseconds) {
        System.Collections.Generic.List<IntPtr> members = OpenMembers();
        try {
            TerminateJobObject(job, 1);
            DateTime deadline = DateTime.UtcNow.AddMilliseconds(milliseconds);
            foreach (IntPtr member in members) {
                int left = (int)Math.Max(0, (deadline - DateTime.UtcNow).TotalMilliseconds);
                if (WaitForSingleObject(member, (uint)left) != 0) { return false; }
            }
            while (true) {
                BasicAccounting info;
                if (QueryInformationJobObject(job, JobObjectBasicAccountingInformation, out info,
                        Marshal.SizeOf(typeof(BasicAccounting)), IntPtr.Zero) && info.ActiveProcesses == 0) {
                    return true;
                }
                if (DateTime.UtcNow > deadline) { return false; }
                Thread.Sleep(100);
            }
        } finally {
            foreach (IntPtr member in members) { CloseHandle(member); }
        }
    }

    public void Dispose() {
        if (process != IntPtr.Zero) { CloseHandle(process); process = IntPtr.Zero; }
        if (job != IntPtr.Zero) { CloseHandle(job); job = IntPtr.Zero; }
    }
}
'@

New-Item -ItemType Directory -Path $ResultDirectory -Force | Out-Null
$LogPath = Join-Path $ResultDirectory 'provision.log'
$ResultPath = Join-Path $ResultDirectory 'result.json'
$Unsaved = $false
$Result = [ordered]@{ schemaVersion = $SchemaVersion; manifest = 'valid'; problems = @(); entries = @() }

function Write-Log([string]$Message) {
    $line = '{0} {1}' -f ([DateTime]::UtcNow.ToString('yyyy-MM-ddTHH:mm:ssZ')), $Message
    Write-Host $line
    try { [System.IO.File]::AppendAllText($LogPath, $line + "`r`n", $Utf8) } catch { }
}

# A result that cannot be saved does not stop the entries. The exit status
# reports it.
function Save-Result {
    try { [System.IO.File]::WriteAllText($ResultPath, (ConvertTo-Json -InputObject $Result -Depth 6), $Utf8) }
    catch {
        Write-Log "could not save ${ResultPath}: $($_.Exception.GetBaseException().Message)"
        $script:Unsaved = $true
    }
}

function Add-Entry([System.Collections.IDictionary]$Entry) {
    $Result.entries = @($Result.entries) + @([pscustomobject]$Entry)
    Save-Result
    $text = ($Entry.Keys | Where-Object { $_ -ne 'kind' } | ForEach-Object { "$_=$($Entry[$_])" }) -join ' '
    Write-Log "$($Entry.kind) $text"
}

# Manifest validation. Each rule stops the run before any change.

# The property names of an object, as one array; $null for another value.
function Get-Keys($Object) {
    if (-not ($Object -is [System.Management.Automation.PSCustomObject])) { return $null }
    , @($Object.PSObject.Properties | ForEach-Object { $_.Name })
}

function Test-Keys($Object, [string[]]$Expected, [string]$Where, [System.Collections.ArrayList]$Problems) {
    $keys = Get-Keys $Object
    if ($null -eq $keys) { [void]$Problems.Add("$Where is not an object"); return $false }
    $valid = $true
    foreach ($key in $keys) {
        if ($Expected -cnotcontains $key) { [void]$Problems.Add("$Where has the unknown key '$key'"); $valid = $false }
    }
    foreach ($key in $Expected) {
        if ($keys -cnotcontains $key) { [void]$Problems.Add("$Where misses the key '$key'"); $valid = $false }
    }
    $valid
}

function Test-Integer($Value) { $Value -is [int] -or $Value -is [long] }

function Test-StringList($Value) {
    if (-not ($Value -is [array])) { return $false }
    foreach ($item in $Value) { if (-not ($item -is [string])) { return $false } }
    $true
}

function Test-Manifest($Manifest) {
    $problems = New-Object System.Collections.ArrayList
    if (-not (Test-Keys $Manifest @('schemaVersion', 'apps', 'registry') 'the manifest' $problems)) { return $problems }
    if (-not ((Test-Integer $Manifest.schemaVersion) -and $Manifest.schemaVersion -eq $SchemaVersion)) {
        [void]$problems.Add("schemaVersion is not $SchemaVersion")
    }
    if (-not ($Manifest.apps -is [array])) { [void]$problems.Add('apps is not a list') }
    else {
        $names = @{}
        for ($i = 0; $i -lt $Manifest.apps.Count; $i++) {
            $app = $Manifest.apps[$i]
            $where = "apps[$i]"
            if (-not (Test-Keys $app @('name', 'url', 'verify', 'arguments', 'installed') $where $problems)) { continue }
            if (-not ($app.name -is [string]) -or $app.name -eq '') { [void]$problems.Add("$where.name is not a name") }
            elseif ($names.ContainsKey($app.name)) { [void]$problems.Add("$where.name repeats '$($app.name)'") }
            else { $names[$app.name] = $true }
            if (-not ($app.url -is [string]) -or -not $app.url.StartsWith('https://', [System.StringComparison]::Ordinal)) {
                [void]$problems.Add("$where.url does not start with https://")
            }
            $verify = Get-Keys $app.verify
            if ($null -eq $verify -or $verify.Count -ne 1) {
                [void]$problems.Add("$where.verify does not hold exactly one of sha256 and signer")
            } elseif ($verify[0] -ceq 'sha256') {
                if (-not ($app.verify.sha256 -is [string]) -or $app.verify.sha256 -notmatch '^[0-9A-Fa-f]{64}$') {
                    [void]$problems.Add("$where.verify.sha256 is not 64 hexadecimal digits")
                }
            } elseif ($verify[0] -ceq 'signer') {
                if (-not ($app.verify.signer -is [string]) -or $app.verify.signer -eq '') {
                    [void]$problems.Add("$where.verify.signer is not a name")
                }
            } else {
                [void]$problems.Add("$where.verify has the unknown key '$($verify[0])'")
            }
            if (-not (Test-StringList $app.arguments)) { [void]$problems.Add("$where.arguments is not a list of strings") }
            if (-not ($app.installed -is [string]) -or $app.installed -eq '') { [void]$problems.Add("$where.installed is not a path") }
        }
    }
    if (-not ($Manifest.registry -is [array])) { [void]$problems.Add('registry is not a list') }
    else {
        for ($i = 0; $i -lt $Manifest.registry.Count; $i++) {
            $entry = $Manifest.registry[$i]
            $where = "registry[$i]"
            if (-not (Test-Keys $entry @('key', 'name', 'type', 'value') $where $problems)) { continue }
            if (-not ($entry.key -is [string]) -or $entry.key -cnotmatch '^(HKCU|HKLM)\\[^\\]') {
                [void]$problems.Add("$where.key does not start with HKCU\ or HKLM\")
            }
            if (-not ($entry.name -is [string])) { [void]$problems.Add("$where.name is not a string") }
            $value = $entry.value
            # A list in type would make switch test each element.
            if (-not ($entry.type -is [string]) -or $RegistryTypes -cnotcontains $entry.type) {
                [void]$problems.Add("$where.type is not one of $($RegistryTypes -join ', ')")
                continue
            }
            $typed = switch -CaseSensitive ($entry.type) {
                'dword' { (Test-Integer $value) -and $value -ge 0 -and $value -le 4294967295 }
                'qword' { (Test-Integer $value) -and $value -ge 0 }
                'string' { $value -is [string] }
                'expandString' { $value -is [string] }
                # Windows ends a multi-string value at its first empty string.
                'multiString' { (Test-StringList $value) -and @($value) -notcontains '' }
            }
            if (-not $typed) { [void]$problems.Add("$where.value does not match type $($entry.type)") }
        }
    }
    $problems
}

# Apps.

# Quotes one argument by the rules of CommandLineToArgvW.
function ConvertTo-Argument([string]$Value) {
    if ($Value.Length -gt 0 -and $Value -notmatch '[\s"]') { return $Value }
    $builder = New-Object System.Text.StringBuilder
    [void]$builder.Append('"')
    $backslashes = 0
    foreach ($character in $Value.ToCharArray()) {
        if ($character -eq [char]'\') { $backslashes++; continue }
        if ($character -eq [char]'"') { [void]$builder.Append([char]'\', 2 * $backslashes + 1) }
        elseif ($backslashes -gt 0) { [void]$builder.Append([char]'\', $backslashes) }
        [void]$builder.Append($character)
        $backslashes = 0
    }
    [void]$builder.Append([char]'\', 2 * $backslashes)
    [void]$builder.Append('"')
    $builder.ToString()
}

function Wait-Task($Task, [datetime]$Deadline) {
    $milliseconds = [Math]::Max(0, [int]($Deadline - [DateTime]::UtcNow).TotalMilliseconds)
    $Task.Wait($milliseconds)
}

# Saves the file at Url to Path within the time limit, which covers each
# redirect and the whole transfer. Each redirect must stay on HTTPS. Returns
# a failure reason, or $null on success.
function Save-Installer([string]$Url, [string]$Path) {
    $deadline = [DateTime]::UtcNow.AddSeconds($DownloadTimeout)
    $uri = [uri]$Url
    $request = $null
    $response = $null
    $stream = $null
    $file = $null
    try {
        for ($hop = 0; ; $hop++) {
            if ($uri.Scheme -ne 'https') {
                Write-Log "download of $Url redirects to a $($uri.Scheme) URL"
                return 'insecure-redirect'
            }
            if ($hop -gt 10) { Write-Log "download of $Url redirects too often"; return 'download-failed' }
            $request = [System.Net.HttpWebRequest]::Create($uri)
            $request.AllowAutoRedirect = $false
            $request.ReadWriteTimeout = $DownloadTimeout * 1000
            $request.UserAgent = 'nix-config-provision'
            $pending = $request.GetResponseAsync()
            if (-not (Wait-Task $pending $deadline)) { $request.Abort(); return 'download-timeout' }
            $response = $pending.Result
            $status = [int]$response.StatusCode
            if (@(301, 302, 303, 307, 308) -notcontains $status) { break }
            $location = $response.Headers['Location']
            $response.Dispose()
            $response = $null
            if (-not $location) { Write-Log "download of $Url has a redirect without a location"; return 'download-failed' }
            $uri = New-Object System.Uri $uri, $location
        }
        $stream = $response.GetResponseStream()
        $file = [System.IO.File]::Create($Path)
        $buffer = New-Object byte[] 1048576
        while ($true) {
            $read = $stream.ReadAsync($buffer, 0, $buffer.Length)
            if (-not (Wait-Task $read $deadline)) { $request.Abort(); return 'download-timeout' }
            if ($read.Result -eq 0) { break }
            $file.Write($buffer, 0, $read.Result)
        }
        $null
    } catch {
        Write-Log "download of $Url failed: $($_.Exception.GetBaseException().Message)"
        'download-failed'
    } finally {
        foreach ($disposable in @($file, $stream, $response)) {
            if ($null -ne $disposable) { try { $disposable.Dispose() } catch { } }
        }
    }
}

# Returns a failure reason, or $null when the file passes.
function Test-Installer($App, [string]$Path) {
    if ($App.verify.PSObject.Properties.Name -contains 'sha256') {
        $hash = (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash
        if (-not [string]::Equals($hash, $App.verify.sha256, [System.StringComparison]::OrdinalIgnoreCase)) { return 'hash-mismatch' }
        return $null
    }
    $signature = Get-AuthenticodeSignature -LiteralPath $Path
    if ($signature.Status -ne [System.Management.Automation.SignatureStatus]::Valid) {
        Write-Log "signature status of $($App.name): $($signature.Status)"
        return 'signature-invalid'
    }
    $name = $signature.SignerCertificate.GetNameInfo([System.Security.Cryptography.X509Certificates.X509NameType]::SimpleName, $false)
    if ($name -cne $App.verify.signer) {
        Write-Log "signer of $($App.name): $name"
        return 'signer-mismatch'
    }
    $null
}

# Removes a directory in one attempt. Returns $false and leaves the
# directory when a running process holds a file in it.
function Remove-Directory([string]$Path) {
    try {
        if (Test-Path -LiteralPath $Path) { Remove-Item -LiteralPath $Path -Recurse -Force }
        $true
    } catch {
        Write-Log "left ${Path}: $($_.Exception.GetBaseException().Message)"
        $false
    }
}

# Compiles the job type once, at the first installer.
function Initialize-Job {
    if (-not ('NixConfigInstallerJob' -as [type])) { Add-Type -TypeDefinition $JobSource }
}

function Wait-Installed([string]$Path) {
    $deadline = [DateTime]::UtcNow.AddSeconds($InstalledTimeout)
    while ($true) {
        if (Test-Path -LiteralPath $Path) { return $true }
        if ([DateTime]::UtcNow -ge $deadline) { return $false }
        Start-Sleep -Milliseconds 500
    }
}

function Stop-InstallerJob($Job, $Entry) {
    if ($Job.Terminate(30000)) { return }
    # A process of the job still runs, so the next installer must not start.
    Write-Log "processes of $($Entry.name) still run after the job ended"
    $Entry.processesRemain = $true
    $script:Blocked = $true
}

function Install-App($App, [string]$Work) {
    $entry = [ordered]@{ kind = 'app'; name = $App.name; status = 'failed'; reason = $null; exitCode = $null; restartNeeded = $false; processesRemain = $false; cleanup = $null }
    $installed = [System.Environment]::ExpandEnvironmentVariables($App.installed)
    if (Test-Path -LiteralPath $installed) {
        $entry.status = 'present'
        return $entry
    }
    if ($script:Blocked) {
        $entry.reason = 'not-started'
        return $entry
    }
    $directory = Join-Path $Work ([guid]::NewGuid().ToString('N'))
    $job = $null
    try {
        New-Item -ItemType Directory -Path $directory | Out-Null
        $leaf = [System.IO.Path]::GetFileName(([uri]$App.url).AbsolutePath)
        if ($leaf -notmatch '^[A-Za-z0-9._-]+\.exe$') { $leaf = 'installer.exe' }
        $file = Join-Path $directory $leaf
        Write-Log "downloading $($App.name) from $($App.url)"
        $entry.reason = Save-Installer $App.url $file
        if ($entry.reason) { return $entry }
        $entry.reason = Test-Installer $App $file
        if ($entry.reason) { return $entry }
        Initialize-Job
        # The command line of an interactive start, as ShellExecuteEx gives
        # it: the quoted path, the arguments and one trailing space. Some
        # installers take another branch when their parameters lack it.
        $commandLine = ((@('"' + $file + '"') + @($App.arguments | ForEach-Object { ConvertTo-Argument $_ })) -join ' ') + ' '
        # A neutral working directory, so that a started app does not hold
        # the download directory.
        $neutral = [System.IO.Path]::GetTempPath()
        try { $job = New-Object NixConfigInstallerJob $file, $commandLine, $neutral }
        catch {
            Write-Log "installer of $($App.name) did not start: $($_.Exception.GetBaseException().Message)"
            $entry.reason = 'installer-start-failed'
            return $entry
        }
        Write-Log "running the installer of $($App.name), process $($job.ProcessId)"
        if (-not $job.WaitForExit($InstallerTimeout * 1000)) {
            $entry.reason = 'installer-timeout'
        } else {
            $entry.exitCode = $job.ExitCode
            switch ($entry.exitCode) {
                0 { }
                3010 { $entry.restartNeeded = $true }
                1641 { $entry.reason = 'restart-started' }
                default { $entry.reason = 'installer-exit' }
            }
            if (-not $entry.reason -and -not (Wait-Installed $installed)) { $entry.reason = 'installed-missing' }
        }
        if ($entry.reason) {
            # No process of a failed app runs beside the next app.
            Stop-InstallerJob $job $entry
            return $entry
        }
        # The processes of a successful installer continue, such as the app.
        $entry.status = 'installed'
        $entry
    } catch {
        Write-Log "app $($App.name) failed: $($_.Exception.GetBaseException().Message)"
        $entry.status = 'failed'
        $entry.reason = 'unexpected-error'
        if ($job) { Stop-InstallerJob $job $entry }
        $entry
    } finally {
        # A cleanup failure changes only the cleanup field.
        try {
            if ($job) { $job.Dispose() }
            if (-not (Remove-Directory $directory)) { $entry.cleanup = 'left' }
        } catch {
            Write-Log "cleanup after $($App.name) failed: $($_.Exception.GetBaseException().Message)"
            $entry.cleanup = 'left'
        }
    }
}

# Registry values.

function Set-RegistryEntry($Value) {
    $entry = [ordered]@{ kind = 'registry'; key = $Value.key; name = $Value.name; status = 'failed'; reason = $null }
    $parts = $Value.key.Split([char[]]@('\'), 2)
    $hive = if ($parts[0] -ceq 'HKCU') { [Microsoft.Win32.RegistryHive]::CurrentUser } else { [Microsoft.Win32.RegistryHive]::LocalMachine }
    $base = $null
    $key = $null
    try {
        $base = [Microsoft.Win32.RegistryKey]::OpenBaseKey($hive, [Microsoft.Win32.RegistryView]::Registry64)
        $key = $base.CreateSubKey($parts[1])
        # The registry takes a dword as a signed 32-bit value: keep the bits.
        if ($Value.type -ceq 'dword') { $data = [System.BitConverter]::ToInt32([System.BitConverter]::GetBytes([uint32]$Value.value), 0) }
        elseif ($Value.type -ceq 'qword') { $data = [int64]$Value.value }
        elseif ($Value.type -ceq 'multiString') { $data = [string[]]@($Value.value) }
        else { $data = [string]$Value.value }
        $key.SetValue($Value.name, $data, $RegistryKinds[$Value.type])
        $entry.status = 'applied'
    } catch {
        Write-Log "registry value $($Value.key) '$($Value.name)' failed: $($_.Exception.GetBaseException().Message)"
        $entry.reason = 'registry-failed'
    } finally {
        if ($key) { $key.Close() }
        if ($base) { $base.Close() }
    }
    $entry
}

# Main.

Write-Log "provisioning from $ManifestPath"
try {
    $manifest = [System.IO.File]::ReadAllText($ManifestPath, $Utf8) | ConvertFrom-Json
    $problems = @(Test-Manifest $manifest)
} catch {
    $problems = @("the manifest is not readable JSON: $($_.Exception.GetBaseException().Message)")
}
if ($problems.Count -gt 0) {
    $Result.manifest = 'invalid'
    $Result.problems = $problems
    Save-Result
    foreach ($problem in $problems) { Write-Log "invalid manifest: $problem" }
    exit 2
}
Save-Result

[System.Net.ServicePointManager]::SecurityProtocol = [System.Net.SecurityProtocolType]::Tls12
try {
    [System.Net.ServicePointManager]::SecurityProtocol = [System.Net.ServicePointManager]::SecurityProtocol -bor [System.Net.SecurityProtocolType]'Tls13'
} catch { }
function New-FailedApp($App, [string]$Reason) {
    [ordered]@{ kind = 'app'; name = $App.name; status = 'failed'; reason = $Reason; exitCode = $null; restartNeeded = $false; processesRemain = $false; cleanup = $null }
}

$Blocked = $false
$apps = @($manifest.apps)
$next = 0
$Work = Join-Path ([System.IO.Path]::GetTempPath()) ('nix-config-provision-' + [guid]::NewGuid().ToString('N'))
try {
    New-Item -ItemType Directory -Path $Work | Out-Null
    for (; $next -lt $apps.Count; $next++) {
        # An error outside Install-App fails this app alone.
        try { $entry = Install-App $apps[$next] $Work }
        catch {
            Write-Log "app $($apps[$next].name) failed: $($_.Exception.GetBaseException().Message)"
            $entry = New-FailedApp $apps[$next] 'unexpected-error'
        }
        Add-Entry $entry
    }
} catch {
    # Each app that did not run fails.
    Write-Log "apps stopped: $($_.Exception.GetBaseException().Message)"
    for (; $next -lt $apps.Count; $next++) { Add-Entry (New-FailedApp $apps[$next] 'not-started') }
} finally {
    $null = Remove-Directory $Work
}
foreach ($value in @($manifest.registry)) { Add-Entry (Set-RegistryEntry $value) }

$failed = @($Result.entries | Where-Object { $_.status -eq 'failed' })
Write-Log "done: $($Result.entries.Count) entries, $($failed.Count) failed"
if ($failed.Count -gt 0 -or $Unsaved) { exit 1 }
exit 0
