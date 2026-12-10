# Scenarios of the WinBoat guest provisioner, for Windows PowerShell 5.1 on a
# disposable Windows runner. The test needs administrator rights: it trusts
# its own certificates in the machine stores and binds a TLS port.
#
# Each scenario enters through provision.ps1 with its public parameters.
# A scenario fails with "ASSERT"; any other error is a test error.
param(
    # Holds provision.ps1 and manifest.json, as Nix built them from the fixture.
    [Parameter(Mandatory = $true)][string]$PayloadDirectory
)

Set-StrictMode -Version 2.0
$ErrorActionPreference = 'Stop'

# The fixture's URLs name this port (checks/fixtures/winboat-guest.nix).
$Port = 47613
$Prefix = "https://localhost:$Port/"
# A plain HTTP listener for the redirect scenario.
$PlainPort = 47614
$PlainPrefix = "http://localhost:$PlainPort/"
$Signer = 'Nacre Fixture Publisher'
$OtherSigner = 'Nacre Other Publisher'
$RegistryRoot = 'Software\NacreFixture'
$Scenarios = @('fixture', 'sha256', 'rerun', 'reject', 'isolate', 'restart-needed',
    'restart-started', 'timeout', 'late-child', 'stall', 'manifest', 'exception', 'redirect', 'held',
    'survive', 'cleanup-left', 'work-root', 'unsaved', 'empty', 'command-line')

$Provisioner = Join-Path $PayloadDirectory 'provision.ps1'
$FixtureManifest = Join-Path $PayloadDirectory 'manifest.json'
foreach ($required in @($Provisioner, $FixtureManifest)) {
    if (-not (Test-Path -LiteralPath $required -PathType Leaf)) {
        throw "missing payload file: $required"
    }
}

$Utf8 = New-Object System.Text.UTF8Encoding $false

$ServerSource = @'
using System;
using System.Collections.Concurrent;
using System.IO;
using System.Net;
using System.Threading;

public class NacreFixtureServer {
    private readonly HttpListener listener = new HttpListener();
    private readonly ManualResetEvent stopped = new ManualResetEvent(false);
    private readonly ConcurrentDictionary<string, int> requests = new ConcurrentDictionary<string, int>();
    private readonly string root;
    private readonly string httpsBase;
    private readonly string httpBase;
    private Thread thread;

    // to-http/<file> redirects to the plain listener's to-https/<file>,
    // which redirects to <file> on the TLS listener.
    public NacreFixtureServer(string prefix, string root, string httpsBase, string httpBase) {
        this.root = root;
        this.httpsBase = httpsBase;
        this.httpBase = httpBase;
        listener.Prefixes.Add(prefix);
    }

    private static void Redirect(HttpListenerContext context, string location) {
        context.Response.StatusCode = 302;
        context.Response.RedirectLocation = location;
        context.Response.Close();
    }

    public void Start() {
        listener.Start();
        thread = new Thread(Loop);
        thread.IsBackground = true;
        thread.Start();
    }

    private void Loop() {
        while (true) {
            HttpListenerContext context;
            try { context = listener.GetContext(); } catch { return; }
            ThreadPool.QueueUserWorkItem(Handle, context);
        }
    }

    private void Handle(object state) {
        HttpListenerContext context = (HttpListenerContext)state;
        string path = context.Request.Url.AbsolutePath.TrimStart('/');
        requests.AddOrUpdate(path, 1, (key, count) => count + 1);
        try {
            if (path.StartsWith("to-http/")) { Redirect(context, httpBase + "to-https/" + path.Substring(8)); return; }
            if (path.StartsWith("to-https/")) { Redirect(context, httpsBase + path.Substring(9)); return; }
            if (path.StartsWith("stall/")) {
                // Announce more than it sends, then never complete.
                context.Response.ContentLength64 = 16 * 1024 * 1024;
                byte[] part = new byte[64 * 1024];
                context.Response.OutputStream.Write(part, 0, part.Length);
                context.Response.OutputStream.Flush();
                stopped.WaitOne();
                context.Response.Abort();
                return;
            }
            string file = Path.Combine(root, path.Replace('/', '\\'));
            if (!File.Exists(file)) {
                context.Response.StatusCode = 404;
                context.Response.Close();
                return;
            }
            byte[] data = File.ReadAllBytes(file);
            context.Response.ContentLength64 = data.Length;
            context.Response.OutputStream.Write(data, 0, data.Length);
            context.Response.Close();
        } catch {
            try { context.Response.Abort(); } catch { }
        }
    }

    public int Count(string path) {
        int count;
        return requests.TryGetValue(path, out count) ? count : 0;
    }

    public int Total() {
        int total = 0;
        foreach (int count in requests.Values) { total += count; }
        return total;
    }

    public void Reset() { requests.Clear(); }

    public void Stop() {
        stopped.Set();
        try { listener.Stop(); listener.Close(); } catch { }
    }
}
'@

# The synthetic installer. It expands %VAR% names in its own arguments.
# Without --marker or --create, it reads NACRE_FIXTURE_MARKER or
# NACRE_FIXTURE_CREATE.
$InstallerSource = @'
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Threading;
using System.Web.Script.Serialization;

public static class NacreFixtureInstaller {
    private static string Quote(string value) { return "\"" + value + "\""; }

    private static void Append(string file, string line) {
        for (int attempt = 0; ; attempt++) {
            try {
                using (FileStream stream = new FileStream(file, FileMode.Append, FileAccess.Write, FileShare.None))
                using (StreamWriter writer = new StreamWriter(stream)) { writer.WriteLine(line); }
                return;
            } catch (IOException) {
                if (attempt > 200) { throw; }
                Thread.Sleep(10);
            }
        }
    }

    private static Process StartSelf(string arguments) {
        ProcessStartInfo info = new ProcessStartInfo(typeof(NacreFixtureInstaller).Assembly.Location, arguments);
        info.UseShellExecute = false;
        info.CreateNoWindow = true;
        return Process.Start(info);
    }

    private static bool Running(int id) {
        try { return !Process.GetProcessById(id).HasExited; } catch (ArgumentException) { return false; }
    }

    public static int Main(string[] args) {
        Dictionary<string, string> options = new Dictionary<string, string>();
        foreach (string argument in args) {
            if (!argument.StartsWith("--")) { continue; }
            int equals = argument.IndexOf('=');
            if (equals < 0) { options[argument.Substring(2)] = ""; continue; }
            options[argument.Substring(2, equals - 2)] = Environment.ExpandEnvironmentVariables(argument.Substring(equals + 1));
        }
        string value;
        foreach (string name in new string[] { "marker", "create" }) {
            string fallback = Environment.GetEnvironmentVariable("NACRE_FIXTURE_" + name.ToUpperInvariant());
            if (!options.ContainsKey(name) && !String.IsNullOrEmpty(fallback)) { options[name] = fallback; }
        }
        int id = Process.GetCurrentProcess().Id;
        string pidlog = options.TryGetValue("pidlog", out value) ? value : null;
        string inherit = pidlog == null ? "" : " --pidlog=" + Quote(pidlog);
        if (pidlog != null) { Append(pidlog, id.ToString()); }
        JavaScriptSerializer json = new JavaScriptSerializer();
        if (options.TryGetValue("marker", out value)) {
            Directory.CreateDirectory(value);
            Dictionary<string, object> marker = new Dictionary<string, object>();
            marker["pid"] = id;
            marker["arguments"] = args;
            marker["commandLine"] = Environment.CommandLine;
            marker["path"] = Process.GetCurrentProcess().MainModule.FileName;
            File.WriteAllText(Path.Combine(value, id + ".json"), json.Serialize(marker));
        }
        if (options.TryGetValue("check-pids", out value)) {
            List<int> running = new List<int>();
            if (File.Exists(value)) {
                foreach (string line in File.ReadAllLines(value)) {
                    int other;
                    if (int.TryParse(line.Trim(), out other) && Running(other)) { running.Add(other); }
                }
            }
            Dictionary<string, object> report = new Dictionary<string, object>();
            report["running"] = running;
            File.WriteAllText(options["check-out"], json.Serialize(report));
        }
        if (options.TryGetValue("child", out value)) { StartSelf("--sleep=" + value + inherit); }
        if (options.TryGetValue("detached", out value)) { StartSelf("--spawn=" + value + inherit); }
        if (options.TryGetValue("spawn", out value)) { StartSelf("--sleep=" + value + inherit); return 0; }
        if (options.TryGetValue("await", out value)) {
            // Continue only after the file exists, at most 120 s.
            for (int wait = 0; wait < 1200 && !File.Exists(value); wait++) { Thread.Sleep(100); }
        }
        if (options.TryGetValue("persist", out value)) {
            // A copy outside the download directory, as an installed app runs.
            Directory.CreateDirectory(Path.GetDirectoryName(value));
            File.Copy(typeof(NacreFixtureInstaller).Assembly.Location, value, true);
            ProcessStartInfo info = new ProcessStartInfo(value, "--sleep=600" + inherit);
            info.UseShellExecute = false;
            info.CreateNoWindow = true;
            Process started = Process.Start(info);
            // Exit only after the started process has recorded its id.
            for (int wait = 0; wait < 200 && pidlog != null; wait++) {
                try { if (Array.IndexOf(File.ReadAllLines(pidlog), started.Id.ToString()) >= 0) { break; } } catch (IOException) { }
                Thread.Sleep(50);
            }
        }
        if (options.TryGetValue("create", out value)) {
            Directory.CreateDirectory(Path.GetDirectoryName(value));
            File.WriteAllText(value, "installed");
        }
        if (options.TryGetValue("sleep", out value)) { Thread.Sleep(int.Parse(value) * 1000); }
        return options.TryGetValue("exit", out value) ? int.Parse(value) : 0;
    }
}
'@

# Resolves a path to its long form, without 8.3 short names.
$LongPathSource = @'
using System.ComponentModel;
using System.Runtime.InteropServices;
using System.Text;

public static class NacreFixturePath {
    [DllImport("kernel32.dll", SetLastError = true, CharSet = CharSet.Unicode)]
    private static extern uint GetLongPathName(string shortPath, StringBuilder longPath, uint length);

    public static string Long(string path) {
        StringBuilder buffer = new StringBuilder(32768);
        uint length = GetLongPathName(path, buffer, (uint)buffer.Capacity);
        if (length == 0 || length >= buffer.Capacity) { throw new Win32Exception(); }
        return buffer.ToString();
    }
}
'@

# Debugs the process on the given line of a process id list and holds its
# exit event, so that the process stays after its job ends.
$DebuggerSource = @'
using System;
using System.IO;
using System.Runtime.InteropServices;
using System.Threading;

public static class NacreFixtureDebugger {
    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern bool DebugActiveProcess(int id);
    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern bool DebugActiveProcessStop(int id);
    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern bool DebugSetProcessKillOnExit(bool kill);
    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern bool WaitForDebugEvent(IntPtr debugEvent, uint milliseconds);
    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern bool ContinueDebugEvent(int processId, int threadId, uint status);

    private const uint ExitProcessDebugEvent = 5;
    private const uint DbgContinue = 0x00010002;

    public static int Main(string[] args) {
        string pidlog = args[0];
        int line = int.Parse(args[1]);
        int hold = int.Parse(args[2]);
        string ready = args[3];
        int id = 0;
        DateTime deadline = DateTime.UtcNow.AddSeconds(60);
        while (id == 0 && DateTime.UtcNow < deadline) {
            try {
                if (File.Exists(pidlog)) {
                    string[] lines = File.ReadAllLines(pidlog);
                    if (lines.Length >= line) { id = int.Parse(lines[line - 1].Trim()); }
                }
            } catch (IOException) { }
            if (id == 0) { Thread.Sleep(100); }
        }
        if (id == 0) { return 2; }
        if (!DebugActiveProcess(id)) { return 3; }
        DebugSetProcessKillOnExit(false);
        File.WriteAllText(ready, id.ToString());
        IntPtr debugEvent = Marshal.AllocHGlobal(1024);
        DateTime release = DateTime.UtcNow.AddSeconds(hold);
        while (DateTime.UtcNow < release) {
            if (!WaitForDebugEvent(debugEvent, 500)) { continue; }
            uint code = (uint)Marshal.ReadInt32(debugEvent, 0);
            int processId = Marshal.ReadInt32(debugEvent, 4);
            int threadId = Marshal.ReadInt32(debugEvent, 8);
            if (code == ExitProcessDebugEvent) {
                // The process stays until this event continues.
                File.WriteAllText(ready + ".exit", processId.ToString());
                int left = (int)Math.Max(0, (release - DateTime.UtcNow).TotalMilliseconds);
                Thread.Sleep(left);
            }
            ContinueDebugEvent(processId, threadId, DbgContinue);
        }
        DebugActiveProcessStop(id);
        return 0;
    }
}
'@

function Fail([string]$Message) { throw "ASSERT: $Message" }

function Assert-Equal($Actual, $Expected, [string]$What) {
    if ($Actual -ne $Expected) { Fail "$What is '$Actual', expected '$Expected'" }
}

# Runs each check and fails with all failed checks together.
function Assert-All([scriptblock[]]$Checks) {
    $failures = @()
    foreach ($check in $Checks) {
        try { & $check } catch {
            $message = $_.Exception.Message
            if (-not $message.StartsWith('ASSERT: ')) { throw }
            $failures += $message.Substring(8)
        }
    }
    if ($failures.Count -gt 0) { Fail ($failures -join '; ') }
}

# A result field, or $null when the result has no such field.
function Get-Field($Entry, [string]$Name) {
    if ($Entry.PSObject.Properties.Name -contains $Name) { $Entry.$Name } else { $null }
}

function Write-Json([string]$Path, $Value) {
    [System.IO.File]::WriteAllText($Path, (ConvertTo-Json -InputObject $Value -Depth 10), $Utf8)
}

function Read-Json([string]$Path) {
    [System.IO.File]::ReadAllText($Path, $Utf8) | ConvertFrom-Json
}

function Get-Sha256([string]$Path) { (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash }

function Assert-PortFree([int]$Port) {
    $owners = @(Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue)
    if ($owners.Count -gt 0) {
        $names = $owners | ForEach-Object {
            $process = Get-Process -Id $_.OwningProcess -ErrorAction SilentlyContinue
            if ($process) { "$($process.ProcessName) ($($_.OwningProcess))" } else { "process $($_.OwningProcess)" }
        }
        throw "port $Port is in use by $($names -join ', ')"
    }
    $excluded = @(netsh int ipv4 show excludedportrange protocol=tcp | ForEach-Object {
            if ($_ -match '^\s*(\d+)\s+(\d+)') { , @([int]$Matches[1], [int]$Matches[2]) }
        })
    foreach ($range in $excluded) {
        if ($Port -ge $range[0] -and $Port -le $range[1]) {
            throw "port $Port is in the excluded port range $($range[0])-$($range[1]) of the TCP/IP stack"
        }
    }
}

function New-Root {
    $path = Join-Path ([System.IO.Path]::GetTempPath()) ('nacre-provision-' + [guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $path | Out-Null
    # The command-line scenario compares paths that hold no short names.
    [NacreFixturePath]::Long($path)
}

# A scenario directory: served files, markers, results and the temporary
# directory that the provisioner downloads to.
function New-Case([string]$Name) {
    $case = Join-Path $script:Root $Name
    foreach ($sub in @('served', 'markers', 'result', 'temp')) {
        New-Item -ItemType Directory -Path (Join-Path $case $sub) -Force | Out-Null
    }
    $script:Server.Reset()
    $script:PlainServer.Reset()
    Remove-FixtureRegistry
    $case
}

function Add-Served([string]$Case, [string]$Name, [string]$Kind) {
    $target = Join-Path $Case "served\$Name"
    Copy-Item -LiteralPath $script:Installer -Destination $target
    switch ($Kind) {
        'signed' { Set-Signature $target $script:SigningCertificate }
        'other' { Set-Signature $target $script:OtherCertificate }
        'unsigned' { }
        default { throw "unknown served kind: $Kind" }
    }
    $target
}

function Set-Signature([string]$Path, $Certificate) {
    $signature = Set-AuthenticodeSignature -LiteralPath $Path -Certificate $Certificate -HashAlgorithm SHA256
    if ($signature.Status -ne 'Valid') { throw "signing $Path gave $($signature.Status)" }
}

function New-App([string]$Name, [string]$Case, [hashtable]$Verify, [string[]]$Extra, [switch]$NoCreate, [string]$Url) {
    $installed = "%NACRE_PROVISION_TEST_ROOT%\$(Split-Path $Case -Leaf)\apps\$Name\app.exe"
    $arguments = @("--marker=%NACRE_PROVISION_TEST_ROOT%\$(Split-Path $Case -Leaf)\markers")
    if (-not $NoCreate) { $arguments += "--create=$installed" }
    if ($Extra) { $arguments += $Extra }
    if (-not $Url) { $Url = "$Prefix$Name.exe" }
    [ordered]@{ name = $Name; url = $Url; verify = $Verify; arguments = $arguments; installed = $installed }
}

function New-Manifest($Apps, $Registry) {
    [ordered]@{ schemaVersion = 1; apps = @($Apps); registry = @($Registry) }
}

# Runs the provisioner with its public parameters. Returns the exit status,
# the result and the elapsed time.
# A -Temp path replaces the case's temporary directory. -BlockResult puts a
# directory where result.json goes. -Environment sets variables for this run.
function Invoke-Provisioner([string]$Case, $Manifest, [hashtable]$Limits = @{}, [string]$Temp, [switch]$BlockResult,
    [hashtable]$Environment = @{}) {
    $manifestPath = Join-Path $Case 'manifest.json'
    if ($Manifest -is [string]) { Copy-Item -LiteralPath $Manifest -Destination $manifestPath -Force }
    else { Write-Json $manifestPath $Manifest }
    $resultDirectory = Join-Path $Case 'result'
    Remove-Item -Path (Join-Path $resultDirectory '*') -Force -ErrorAction SilentlyContinue
    if ($BlockResult) { New-Item -ItemType Directory -Path (Join-Path $resultDirectory 'result.json') -Force | Out-Null }
    $arguments = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', $Provisioner,
        '-ManifestPath', $manifestPath, '-ResultDirectory', $resultDirectory)
    foreach ($key in $Limits.Keys) { $arguments += @("-$key", [string]$Limits[$key]) }
    $saved = @{ TEMP = $env:TEMP; TMP = $env:TMP; NACRE_PROVISION_TEST_ROOT = $env:NACRE_PROVISION_TEST_ROOT }
    foreach ($key in $Environment.Keys) { $saved[$key] = [System.Environment]::GetEnvironmentVariable($key) }
    foreach ($key in $Environment.Keys) { Set-Item -Path "env:$key" -Value $Environment[$key] }
    $env:TEMP = if ($Temp) { $Temp } else { Join-Path $Case 'temp' }
    $env:TMP = $env:TEMP
    $env:NACRE_PROVISION_TEST_ROOT = $script:Root
    $watch = [System.Diagnostics.Stopwatch]::StartNew()
    try {
        # Wait for the provisioner itself. A pipe on its output would also
        # wait for each process that an installer leaves running.
        $info = New-Object System.Diagnostics.ProcessStartInfo 'powershell.exe'
        $info.Arguments = ($arguments | ForEach-Object { if ($_.StartsWith('-')) { $_ } else { '"' + $_ + '"' } }) -join ' '
        $info.UseShellExecute = $false
        $process = [System.Diagnostics.Process]::Start($info)
        $process.WaitForExit()
        $exit = $process.ExitCode
    } finally {
        $watch.Stop()
        foreach ($key in $saved.Keys) {
            if ($null -eq $saved[$key]) { Remove-Item -Path "env:$key" -ErrorAction SilentlyContinue }
            else { Set-Item -Path "env:$key" -Value $saved[$key] }
        }
    }
    $resultFile = Join-Path $resultDirectory 'result.json'
    $result = $null
    if (Test-Path -LiteralPath $resultFile -PathType Leaf) { $result = Read-Json $resultFile }
    [pscustomobject]@{ Exit = $exit; Result = $result; Seconds = $watch.Elapsed.TotalSeconds }
}

function Get-Entry($Run, [string]$Kind, [string]$Name, [string]$Key) {
    if ($null -eq $Run.Result) { Fail 'result.json is missing' }
    $entries = @($Run.Result.entries | Where-Object {
            $_.kind -eq $Kind -and $_.name -eq $Name -and ($Kind -ne 'registry' -or $_.key -eq $Key)
        })
    if ($entries.Count -ne 1) { Fail "result.json has $($entries.Count) entries for $Kind '$Key' '$Name'" }
    $entries[0]
}

function Assert-App($Run, [string]$Name, [string]$Status, [string]$Reason) {
    $entry = Get-Entry $Run 'app' $Name
    Assert-Equal $entry.status $Status "status of app $Name"
    if ($Reason) { Assert-Equal $entry.reason $Reason "reason of app $Name" }
    $entry
}

function Assert-Exit($Run, [bool]$Success) {
    if ($Success -and $Run.Exit -ne 0) { Fail "exit status is $($Run.Exit), expected 0" }
    if (-not $Success -and $Run.Exit -eq 0) { Fail 'exit status is 0, expected a failure' }
}

function Assert-Within($Run, [int]$Seconds) {
    if ($Run.Seconds -gt $Seconds) { Fail ("the run took {0:N0} s, over the bound of $Seconds s" -f $Run.Seconds) }
}

function Get-Markers([string]$Case) {
    @(Get-ChildItem -LiteralPath (Join-Path $Case 'markers') -Filter '*.json' -ErrorAction SilentlyContinue |
            ForEach-Object { Read-Json $_.FullName })
}

# The provisioner removes its download directory, also after an app that it
# started keeps running.
function Assert-NoDownloads([string]$Case) {
    $left = @(Get-ChildItem -LiteralPath (Join-Path $Case 'temp') -Recurse -Force -ErrorAction SilentlyContinue)
    if ($left.Count -gt 0) { Fail "downloads remain: $(($left | ForEach-Object Name) -join ', ')" }
}

function Get-PendingRenames {
    $key = [Microsoft.Win32.Registry]::LocalMachine.OpenSubKey('SYSTEM\CurrentControlSet\Control\Session Manager')
    try { @($key.GetValue('PendingFileRenameOperations', @())) -join '|' } finally { $key.Close() }
}

function Get-RunningPids([string]$PidLog) {
    if (-not (Test-Path -LiteralPath $PidLog)) { return @() }
    @(Get-Content -LiteralPath $PidLog | ForEach-Object { [int]$_ } |
            Where-Object { Get-Process -Id $_ -ErrorAction SilentlyContinue })
}

function Remove-FixtureRegistry {
    $hive = [Microsoft.Win32.Registry]::CurrentUser
    if ($hive.OpenSubKey($RegistryRoot)) { $hive.DeleteSubKeyTree($RegistryRoot) }
}

function Open-Key([string]$Key) {
    $parts = $Key.Split([char[]]@('\'), 2)
    $hive = switch ($parts[0]) {
        'HKCU' { [Microsoft.Win32.Registry]::CurrentUser }
        'HKLM' { [Microsoft.Win32.Registry]::LocalMachine }
        default { throw "unknown hive in $Key" }
    }
    $hive.OpenSubKey($parts[1])
}

$Kinds = @{ dword = 'DWord'; qword = 'QWord'; string = 'String'; expandString = 'ExpandString'; multiString = 'MultiString' }

# Reads the value back and compares kind and data. A dword reads back as a
# signed 32-bit value, so compare its bits as unsigned.
function Assert-RegistryValue($Entry) {
    $key = Open-Key $Entry.key
    if ($null -eq $key) { Fail "registry key $($Entry.key) is missing" }
    try {
        if (-not ($key.GetValueNames() -contains $Entry.name)) { Fail "registry value $($Entry.key) '$($Entry.name)' is missing" }
        Assert-Equal ([string]$key.GetValueKind($Entry.name)) $Kinds[$Entry.type] "kind of $($Entry.key) '$($Entry.name)'"
        $data = $key.GetValue($Entry.name, $null, [Microsoft.Win32.RegistryValueOptions]::DoNotExpandEnvironmentNames)
        switch ($Entry.type) {
            'dword' {
                $bits = [System.BitConverter]::ToUInt32([System.BitConverter]::GetBytes([int32]$data), 0)
                Assert-Equal ([uint64]$bits) ([uint64]$Entry.value) "data of $($Entry.key) '$($Entry.name)'"
            }
            'qword' { Assert-Equal ([int64]$data) ([int64]$Entry.value) "data of $($Entry.key) '$($Entry.name)'" }
            'multiString' {
                $expected = @($Entry.value)
                $actual = @($data)
                if ($actual.Count -ne $expected.Count -or (Compare-Object $actual $expected -SyncWindow 0 -CaseSensitive)) {
                    Fail "data of $($Entry.key) '$($Entry.name)' is '$($actual -join '|')', expected '$($expected -join '|')'"
                }
            }
            default {
                if (-not [string]::Equals([string]$data, [string]$Entry.value, [System.StringComparison]::Ordinal)) {
                    Fail "data of $($Entry.key) '$($Entry.name)' differs"
                }
            }
        }
    } finally { $key.Close() }
}

function Assert-KeyAbsent([string]$Key) {
    $opened = Open-Key $Key
    if ($opened) { $opened.Close(); Fail "registry key $Key exists" }
}

# Scenarios.

$Tests = [ordered]@{}

# B5: the payload that Nix built from the fixture declaration.
$Tests['fixture'] = {
    $case = New-Case 'fixture'
    $manifest = Read-Json $FixtureManifest
    $signed = @($manifest.apps | Where-Object { $_.verify.PSObject.Properties.Name -contains 'signer' })
    $hashed = @($manifest.apps | Where-Object { $_.verify.PSObject.Properties.Name -contains 'sha256' })
    if ($signed.Count -ne 1 -or $hashed.Count -ne 1) { Fail 'the fixture needs one signer app and one sha256 app' }
    $signed = $signed[0]
    $hashed = $hashed[0]
    if (-not ($signed.verify.signer -eq $Signer)) { Fail "the fixture signer is '$($signed.verify.signer)'" }
    if (-not (@($signed.arguments) | Where-Object { $_.Contains(' ') -and $_.Contains('"') })) {
        Fail 'the fixture has no argument with a space and a quote'
    }
    $types = @($manifest.registry | ForEach-Object type | Sort-Object -Unique)
    if ($types.Count -ne 5) { Fail "the fixture covers registry types $($types -join ', ')" }
    $dwords = @($manifest.registry | Where-Object type -EQ 'dword' | ForEach-Object { [uint64]$_.value })
    foreach ($boundary in @(0, 2147483647, 2147483648, 4294967295)) {
        if (-not ($dwords -contains [uint64]$boundary)) { Fail "the fixture has no dword $boundary" }
    }
    if (-not ($manifest.registry | Where-Object { $_.type -eq 'qword' -and [int64]$_.value -eq [int64]::MaxValue })) {
        Fail 'the fixture has no qword 9223372036854775807'
    }
    if (-not ($manifest.registry | Where-Object { $_.name -eq '' })) { Fail 'the fixture has no default value' }
    if (-not ($manifest.registry | Where-Object { $_.value -is [string] -and $_.value -match '[^\x00-\x7F]' })) {
        Fail 'the fixture has no non-ASCII string'
    }
    foreach ($app in @($signed, $hashed)) {
        if (-not $app.url.StartsWith($Prefix)) { Fail "fixture URL $($app.url) does not use $Prefix" }
    }
    $signedFile = $signed.url.Substring($Prefix.Length)
    $hashedFile = $hashed.url.Substring($Prefix.Length)
    Add-Served $case $signedFile 'signed' | Out-Null
    $served = Add-Served $case $hashedFile 'unsigned'
    if ((Get-Sha256 $served) -eq $hashed.verify.sha256) { Fail 'the served file matches the fixed fixture hash' }
    # The fixture's markers live under the root, not under the case.
    New-Item -ItemType Directory -Path (Join-Path $script:Root 'markers') -Force | Out-Null

    $run = Invoke-Provisioner $case $FixtureManifest
    Assert-App $run $signed.name 'installed' | Out-Null
    Assert-App $run $hashed.name 'failed' 'hash-mismatch' | Out-Null
    Assert-Exit $run $false
    $installed = [System.Environment]::ExpandEnvironmentVariables(($signed.installed -replace '%NACRE_PROVISION_TEST_ROOT%', $script:Root))
    if (-not (Test-Path -LiteralPath $installed)) { Fail "installed path $installed is missing" }
    $markers = @(Get-ChildItem -LiteralPath (Join-Path $script:Root 'markers') -Filter '*.json' | ForEach-Object { Read-Json $_.FullName })
    Assert-Equal $markers.Count 1 'number of installer runs'
    $received = @($markers[0].arguments)
    $declared = @($signed.arguments)
    if ($received.Count -ne $declared.Count) { Fail "installer got $($received.Count) arguments, expected $($declared.Count)" }
    for ($i = 0; $i -lt $declared.Count; $i++) {
        if (-not [string]::Equals($received[$i], $declared[$i], [System.StringComparison]::Ordinal)) {
            Fail "installer argument $i is '$($received[$i])', expected '$($declared[$i])'"
        }
    }
    Assert-Equal $script:Server.Count($signedFile) 1 "requests for $signedFile"
    Assert-Equal $script:Server.Count($hashedFile) 1 "requests for $hashedFile"
    foreach ($entry in @($manifest.registry)) {
        Assert-Equal (Get-Entry $run 'registry' $entry.name $entry.key).status 'applied' "status of $($entry.key) '$($entry.name)'"
        Assert-RegistryValue $entry
    }
}

# B6: a sha256 written with lower-case digits; Get-FileHash gives upper case.
$Tests['sha256'] = {
    $case = New-Case 'sha256'
    $file = Add-Served $case 'hashed.exe' 'unsigned'
    $app = New-App 'hashed' $case @{ sha256 = (Get-Sha256 $file).ToLowerInvariant() }
    $run = Invoke-Provisioner $case (New-Manifest @($app) @())
    Assert-App $run 'hashed' 'installed' | Out-Null
    Assert-Exit $run $true
    Assert-Equal @(Get-Markers $case).Count 1 'number of installer runs'
    if (-not (Test-Path -LiteralPath (Join-Path $case 'apps\hashed\app.exe'))) { Fail 'installed path is missing' }
}

# B7: a second run repeats nothing that is present.
$Tests['rerun'] = {
    $case = New-Case 'rerun'
    $file = Add-Served $case 'again.exe' 'unsigned'
    $app = New-App 'again' $case @{ sha256 = Get-Sha256 $file }
    $value = [ordered]@{ key = "HKCU\$RegistryRoot\Rerun"; name = 'Value'; type = 'dword'; value = 7 }
    $manifest = New-Manifest @($app) @($value)
    $first = Invoke-Provisioner $case $manifest
    Assert-Exit $first $true
    Assert-App $first 'again' 'installed' | Out-Null
    $script:Server.Reset()
    Remove-Item -Path (Join-Path $case 'markers\*') -Force
    $second = Invoke-Provisioner $case $manifest
    Assert-Exit $second $true
    Assert-App $second 'again' 'present' | Out-Null
    Assert-Equal (Get-Entry $second 'registry' 'Value' $value.key).status 'applied' 'status of the registry value'
    Assert-Equal $script:Server.Total() 0 'requests of the second run'
    Assert-Equal @(Get-Markers $case).Count 0 'installer runs of the second run'
}

# B8: verification failures never run the installer.
$Tests['reject'] = {
    $case = New-Case 'reject'
    Add-Served $case 'wrong-hash.exe' 'unsigned' | Out-Null
    Add-Served $case 'unsigned.exe' 'unsigned' | Out-Null
    Add-Served $case 'other-signer.exe' 'other' | Out-Null
    $apps = @(
        (New-App 'wrong-hash' $case @{ sha256 = Get-Sha256 $Provisioner }),
        (New-App 'unsigned' $case @{ signer = $Signer }),
        (New-App 'other-signer' $case @{ signer = $Signer })
    )
    $run = Invoke-Provisioner $case (New-Manifest $apps @())
    Assert-App $run 'wrong-hash' 'failed' 'hash-mismatch' | Out-Null
    Assert-App $run 'unsigned' 'failed' 'signature-invalid' | Out-Null
    Assert-App $run 'other-signer' 'failed' 'signer-mismatch' | Out-Null
    Assert-Exit $run $false
    Assert-Equal @(Get-Markers $case).Count 0 'number of installer runs'
    Assert-NoDownloads $case
}

# B9: one failed app does not stop the next.
$Tests['isolate'] = {
    $case = New-Case 'isolate'
    $pidlog = Join-Path $case 'exit.pids'
    foreach ($name in @('b-exit', 'c-no-path', 'd-valid')) { Add-Served $case "$name.exe" 'signed' | Out-Null }
    $apps = @(
        (New-App 'a-missing' $case @{ signer = $Signer }),
        (New-App 'b-exit' $case @{ signer = $Signer } @("--pidlog=$pidlog", '--child=600', '--exit=3') -NoCreate),
        (New-App 'c-no-path' $case @{ signer = $Signer } -NoCreate),
        (New-App 'd-valid' $case @{ signer = $Signer })
    )
    $run = Invoke-Provisioner $case (New-Manifest $apps @()) @{ InstalledTimeout = 3 }
    Assert-Within $run 120
    Assert-App $run 'a-missing' 'failed' 'download-failed' | Out-Null
    Assert-App $run 'b-exit' 'failed' 'installer-exit' | Out-Null
    Assert-App $run 'c-no-path' 'failed' 'installed-missing' | Out-Null
    Assert-App $run 'd-valid' 'installed' | Out-Null
    Assert-Exit $run $false
    # A failed installer's job ends, also after a non-zero exit status.
    $running = @(Get-RunningPids $pidlog)
    if ($running.Count -gt 0) { Fail "processes of b-exit still run: $($running -join ', ')" }
}

# B10: 3010 is success that needs a restart.
$Tests['restart-needed'] = {
    $case = New-Case 'restart-needed'
    Add-Served $case 'reboot.exe' 'signed' | Out-Null
    $app = New-App 'reboot' $case @{ signer = $Signer } @('--exit=3010')
    $run = Invoke-Provisioner $case (New-Manifest @($app) @())
    $entry = Assert-App $run 'reboot' 'installed'
    Assert-Equal $entry.restartNeeded $true 'restartNeeded'
    Assert-Exit $run $true
}

# B17: 1641 means the installer already started a restart.
$Tests['restart-started'] = {
    $case = New-Case 'restart-started'
    Add-Served $case 'rebooting.exe' 'signed' | Out-Null
    $pidlog = Join-Path $case 'rebooting.pids'
    $app = New-App 'rebooting' $case @{ signer = $Signer } @("--pidlog=$pidlog", '--child=600', '--exit=1641')
    $run = Invoke-Provisioner $case (New-Manifest @($app) @())
    Assert-App $run 'rebooting' 'failed' 'restart-started' | Out-Null
    Assert-Exit $run $false
    $running = @(Get-RunningPids $pidlog)
    if ($running.Count -gt 0) { Fail "processes of rebooting still run: $($running -join ', ')" }
}

# B11: the installer limit ends the whole process tree.
$Tests['timeout'] = {
    $case = New-Case 'timeout'
    $pidlog = Join-Path $case 'tree.pids'
    foreach ($name in @('waits', 'detaches', 'after')) { Add-Served $case "$name.exe" 'signed' | Out-Null }
    $apps = @(
        (New-App 'waits' $case @{ signer = $Signer } @("--pidlog=$pidlog", '--child=600', '--sleep=600')),
        (New-App 'detaches' $case @{ signer = $Signer } @("--pidlog=$pidlog", '--detached=600', '--sleep=600')),
        (New-App 'after' $case @{ signer = $Signer })
    )
    $run = Invoke-Provisioner $case (New-Manifest $apps @()) @{ InstallerTimeout = 5 }
    Assert-Within $run 120
    Assert-App $run 'waits' 'failed' 'installer-timeout' | Out-Null
    Assert-App $run 'detaches' 'failed' 'installer-timeout' | Out-Null
    Assert-App $run 'after' 'installed' | Out-Null
    $count = @(Get-Content -LiteralPath $pidlog -ErrorAction SilentlyContinue).Count
    # waits and its child; detaches, its parent and the grandchild.
    if ($count -lt 5) { Fail "the process trees recorded $count processes, expected 5" }
    $running = @(Get-RunningPids $pidlog)
    if ($running.Count -gt 0) { Fail "processes still run: $($running -join ', ')" }
}

# B18: a late child ends before the next installer starts.
$Tests['late-child'] = {
    $case = New-Case 'late-child'
    $pidlog = Join-Path $case 'late.pids'
    $report = Join-Path $case 'late-check.json'
    foreach ($name in @('leaves-child', 'next')) { Add-Served $case "$name.exe" 'signed' | Out-Null }
    $apps = @(
        (New-App 'leaves-child' $case @{ signer = $Signer } @("--pidlog=$pidlog", '--child=600') -NoCreate),
        (New-App 'next' $case @{ signer = $Signer } @("--check-pids=$pidlog", "--check-out=$report"))
    )
    $run = Invoke-Provisioner $case (New-Manifest $apps @()) @{ InstalledTimeout = 3 }
    Assert-Within $run 120
    Assert-App $run 'leaves-child' 'failed' 'installed-missing' | Out-Null
    Assert-App $run 'next' 'installed' | Out-Null
    $count = @(Get-Content -LiteralPath $pidlog -ErrorAction SilentlyContinue).Count
    if ($count -lt 2) { Fail "the first installer recorded $count processes, expected 2" }
    if (-not (Test-Path -LiteralPath $report)) { Fail 'the next installer wrote no report' }
    $seen = @((Read-Json $report).running)
    if ($seen.Count -gt 0) { Fail "the next installer saw running processes: $($seen -join ', ')" }
    $running = @(Get-RunningPids $pidlog)
    if ($running.Count -gt 0) { Fail "processes still run: $($running -join ', ')" }
}

# B12: a download that never completes ends at the download limit.
$Tests['stall'] = {
    $case = New-Case 'stall'
    Add-Served $case 'later.exe' 'signed' | Out-Null
    $apps = @(
        (New-App 'stalled' $case @{ signer = $Signer } -Url "${Prefix}stall/stalled.exe"),
        (New-App 'later' $case @{ signer = $Signer })
    )
    $run = Invoke-Provisioner $case (New-Manifest $apps @()) @{ DownloadTimeout = 5 }
    Assert-Within $run 120
    Assert-App $run 'stalled' 'failed' 'download-timeout' | Out-Null
    Assert-App $run 'later' 'installed' | Out-Null
    Assert-Equal $script:Server.Count('stall/stalled.exe') 1 'requests for the stalled file'
    Assert-NoDownloads $case
}

# B13: an invalid manifest changes nothing.
$Tests['manifest'] = {
    $case = New-Case 'manifest'
    Add-Served $case 'valid.exe' 'signed' | Out-Null
    $key = "HKCU\$RegistryRoot\Manifest"
    $build = {
        $app = New-App 'valid' $case @{ signer = $Signer }
        $value = [ordered]@{ key = $key; name = 'Value'; type = 'dword'; value = 1 }
        New-Manifest @($app) @($value)
    }
    $variants = [ordered]@{
        'unknown-key' = { param($m) $m['extra'] = 1 }
        'missing-key' = { param($m) $m.apps[0].Remove('installed') }
        'schema-version' = { param($m) $m['schemaVersion'] = 2 }
        'http-url' = { param($m) $m.apps[0]['url'] = 'http://localhost:47613/valid.exe' }
        'both-verify' = { param($m) $m.apps[0]['verify'] = @{ signer = $Signer; sha256 = ('a' * 64) } }
        'no-verify' = { param($m) $m.apps[0]['verify'] = @{} }
        'wide-dword' = { param($m) $m.registry[0]['value'] = 4294967296 }
        'type-list' = { param($m) $m.registry[0]['type'] = @('dword') }
        'empty-line' = { param($m) $m.registry[0]['type'] = 'multiString'; $m.registry[0]['value'] = @('line', '') }
    }
    # The unchanged manifest is valid, so each variant fails for its change.
    $control = Invoke-Provisioner $case (& $build)
    Assert-Exit $control $true
    Assert-App $control 'valid' 'installed' | Out-Null
    $failures = @()
    foreach ($name in $variants.Keys) {
        $script:Server.Reset()
        Remove-FixtureRegistry
        Remove-Item -Path (Join-Path $case 'apps') -Recurse -Force -ErrorAction SilentlyContinue
        $manifest = & $build
        & $variants[$name] $manifest
        $run = Invoke-Provisioner $case $manifest
        if ($run.Exit -eq 0) { $failures += "$name exited 0" }
        if ($script:Server.Total() -ne 0) { $failures += "$name made $($script:Server.Total()) requests" }
        $opened = Open-Key $key
        if ($opened) { $opened.Close(); $failures += "$name wrote the registry" }
    }
    if ($failures.Count -gt 0) { Fail ($failures -join '; ') }
}

# An error in one app fails that app alone.
$Tests['exception'] = {
    $case = New-Case 'exception'
    Add-Served $case 'after-error.exe' 'signed' | Out-Null
    $apps = @(
        (New-App 'bad-url' $case @{ signer = $Signer } -Url 'https://['),
        (New-App 'after-error' $case @{ signer = $Signer })
    )
    $value = [ordered]@{ key = "HKCU\$RegistryRoot\Exception"; name = 'Value'; type = 'string'; value = 'set' }
    $run = Invoke-Provisioner $case (New-Manifest $apps @($value))
    Assert-App $run 'bad-url' 'failed' 'unexpected-error' | Out-Null
    Assert-App $run 'after-error' 'installed' | Out-Null
    Assert-Equal (Get-Entry $run 'registry' 'Value' $value.key).status 'applied' 'status of the registry value'
    Assert-Exit $run $false
}

# A redirect chain with a plain HTTP hop never downloads.
$Tests['redirect'] = {
    $case = New-Case 'redirect'
    Add-Served $case 'downgrade.exe' 'signed' | Out-Null
    Add-Served $case 'secure.exe' 'signed' | Out-Null
    $apps = @(
        (New-App 'downgrade' $case @{ signer = $Signer } -Url "${Prefix}to-http/downgrade.exe"),
        (New-App 'secure' $case @{ signer = $Signer } -Url "${Prefix}to-https/secure.exe")
    )
    $run = Invoke-Provisioner $case (New-Manifest $apps @())
    Assert-App $run 'downgrade' 'failed' 'insecure-redirect' | Out-Null
    Assert-Equal $script:PlainServer.Total() 0 'requests to the plain HTTP listener'
    Assert-Equal @(Get-Markers $case).Count 1 'number of installer runs'
    Assert-App $run 'secure' 'installed' | Out-Null
}

# A process that outlives the job stops the later installers. The installer
# fails only after the debugger holds its child, so no timer races.
$Tests['held'] = {
    $case = New-Case 'held'
    $pidlog = Join-Path $case 'held.pids'
    $ready = Join-Path $case 'held.ready'
    foreach ($name in @('held', 'next')) { Add-Served $case "$name.exe" 'signed' | Out-Null }
    $apps = @(
        (New-App 'held' $case @{ signer = $Signer } @("--pidlog=$pidlog", '--child=600', "--await=$ready", '--exit=3') -NoCreate),
        (New-App 'next' $case @{ signer = $Signer })
    )
    $value = [ordered]@{ key = "HKCU\$RegistryRoot\Held"; name = 'Value'; type = 'dword'; value = 1 }
    # The debugger holds the child, the second process of the list, for 60 s.
    $debugger = Start-Process -FilePath $script:Debugger -ArgumentList @("`"$pidlog`"", '2', '60', "`"$ready`"") -PassThru -WindowStyle Hidden
    try {
        $run = Invoke-Provisioner $case (New-Manifest $apps @($value))
        if (-not (Test-Path -LiteralPath $ready)) { throw "the debugger did not hold the child: exit $($debugger.ExitCode)" }
        Assert-All @(
            { Assert-Within $run 120 },
            # The original reason stays beside the flag.
            { Assert-App $run 'held' 'failed' 'installer-exit' | Out-Null },
            { Assert-Equal (Get-Field (Get-Entry $run 'app' 'held') 'processesRemain') $true 'processesRemain of held' },
            { Assert-App $run 'next' 'failed' 'not-started' | Out-Null },
            { Assert-Equal $script:Server.Count('next.exe') 0 'requests for next.exe' },
            { Assert-Equal (Get-Entry $run 'registry' 'Value' $value.key).status 'applied' 'status of the registry value' },
            { Assert-Exit $run $false }
        )
    } finally {
        if (-not $debugger.WaitForExit(90000)) { $debugger.Kill() }
    }
}

# A process that a successful installer starts keeps running.
$Tests['survive'] = {
    $case = New-Case 'survive'
    $pidlog = Join-Path $case 'survive.pids'
    foreach ($name in @('starter', 'second')) { Add-Served $case "$name.exe" 'signed' | Out-Null }
    $apps = @(
        (New-App 'starter' $case @{ signer = $Signer } @("--pidlog=$pidlog", "--persist=$case\persist\app.exe")),
        (New-App 'second' $case @{ signer = $Signer })
    )
    $run = Invoke-Provisioner $case (New-Manifest $apps @())
    Assert-App $run 'starter' 'installed' | Out-Null
    Assert-App $run 'second' 'installed' | Out-Null
    Assert-Exit $run $true
    $lines = @(Get-Content -LiteralPath $pidlog -ErrorAction SilentlyContinue)
    if ($lines.Count -lt 2) { Fail "the starter recorded $($lines.Count) processes, expected 2" }
    if (-not (Get-Process -Id ([int]$lines[1]) -ErrorAction SilentlyContinue)) { Fail 'the started app no longer runs' }
    Assert-NoDownloads $case
}

# A running installer image holds its download directory. The directory
# stays, and nothing is scheduled for the next Windows start.
$Tests['cleanup-left'] = {
    $case = New-Case 'cleanup-left'
    $pidlog = Join-Path $case 'left.pids'
    Add-Served $case 'holder.exe' 'signed' | Out-Null
    $app = New-App 'holder' $case @{ signer = $Signer } @("--pidlog=$pidlog", '--child=600')
    $before = Get-PendingRenames
    $run = Invoke-Provisioner $case (New-Manifest @($app) @())
    Assert-All @(
        { Assert-App $run 'holder' 'installed' | Out-Null },
        { Assert-Equal (Get-Field (Get-Entry $run 'app' 'holder') 'cleanup') 'left' 'cleanup of holder' },
        { if ((Get-PendingRenames) -ne $before) { Fail 'PendingFileRenameOperations changed' } },
        {
            $left = @(Get-ChildItem -LiteralPath (Join-Path $case 'temp') -Recurse -Force -Filter 'holder.exe')
            if ($left.Count -ne 1) { Fail "the held download is gone" }
        },
        { Assert-Exit $run $true }
    )
}

# A work directory that cannot exist fails each app. Registry values still
# apply.
$Tests['work-root'] = {
    $case = New-Case 'work-root'
    $file = Join-Path $case 'not-a-directory'
    [System.IO.File]::WriteAllText($file, 'file')
    $apps = @((New-App 'first' $case @{ signer = $Signer }), (New-App 'second' $case @{ signer = $Signer }))
    $value = [ordered]@{ key = "HKCU\$RegistryRoot\WorkRoot"; name = 'Value'; type = 'dword'; value = 1 }
    $run = Invoke-Provisioner $case (New-Manifest $apps @($value)) -Temp $file
    Assert-All @(
        { Assert-App $run 'first' 'failed' 'not-started' | Out-Null },
        { Assert-App $run 'second' 'failed' 'not-started' | Out-Null },
        { Assert-Equal (Get-Entry $run 'registry' 'Value' $value.key).status 'applied' 'status of the registry value' },
        { Assert-Exit $run $false }
    )
}

# A result that cannot be saved fails the run, after each entry ran.
$Tests['unsaved'] = {
    $case = New-Case 'unsaved'
    $key = "HKCU\$RegistryRoot\Unsaved"
    $value = [ordered]@{ key = $key; name = 'Value'; type = 'dword'; value = 1 }
    $run = Invoke-Provisioner $case (New-Manifest @() @($value)) -BlockResult
    $log = Join-Path $case 'result\provision.log'
    Assert-All @(
        { Assert-Exit $run $false },
        {
            $opened = Open-Key $key
            if ($null -eq $opened) { Fail 'the registry value was not applied' }
            $opened.Close()
        },
        {
            $text = if (Test-Path -LiteralPath $log) { [System.IO.File]::ReadAllText($log) } else { '' }
            if (-not $text.Contains('could not save')) { Fail 'provision.log does not report the unsaved result' }
        }
    )
}

# An empty declaration is a valid manifest with nothing to do.
$Tests['empty'] = {
    $case = New-Case 'empty'
    $run = Invoke-Provisioner $case (New-Manifest @() @())
    Assert-Exit $run $true
    if ($null -eq $run.Result) { Fail 'result.json is missing' }
    Assert-Equal $run.Result.manifest 'valid' 'manifest status'
    $entries = @($run.Result.entries | Where-Object { $null -ne $_ })
    Assert-Equal $entries.Count 0 'number of entries'
}

# Each installer gets the command line of an interactive start: its path in
# double quotes, the arguments and one trailing space.
$Tests['command-line'] = {
    $case = New-Case 'command-line'
    $runs = [ordered]@{ 'with-arguments' = @('/S', '/quiet'); 'no-arguments' = @() }
    $expected = @{ 'with-arguments' = ' /S /quiet '; 'no-arguments' = ' ' }
    $failures = @()
    foreach ($name in $runs.Keys) {
        Add-Served $case "$name.exe" 'signed' | Out-Null
        $run = Join-Path $case $name
        foreach ($sub in @('markers', 'result', 'temp')) { New-Item -ItemType Directory -Path (Join-Path $run $sub) -Force | Out-Null }
        $installed = Join-Path $run 'apps\app.exe'
        $app = [ordered]@{ name = $name; url = "$Prefix$name.exe"; verify = @{ signer = $Signer }; arguments = @($runs[$name]); installed = $installed }
        $result = Invoke-Provisioner $run (New-Manifest @($app) @()) -Environment @{
            NACRE_FIXTURE_MARKER = Join-Path $run 'markers'
            NACRE_FIXTURE_CREATE = $installed
        }
        $markers = @(Get-Markers $run)
        if ($markers.Count -ne 1) {
            $status = if ($result.Result) { @($result.Result.entries | ForEach-Object { "$($_.status) $($_.reason)" }) -join ', ' } else { 'no result' }
            $failures += "${name}: $($markers.Count) installer runs ($status)"
            continue
        }
        $raw = [string]$markers[0].commandLine
        $path = [string]$markers[0].path
        if (-not $raw.StartsWith('"' + $path + '"', [System.StringComparison]::OrdinalIgnoreCase)) {
            $failures += "${name}: the command line does not start with the quoted path [$path]"
        }
        # The rest follows the path and one closing quote after it.
        $at = $raw.IndexOf($path, [System.StringComparison]::OrdinalIgnoreCase)
        $rest = $raw
        if ($at -ge 0) {
            $rest = $raw.Substring($at + $path.Length)
            if ($rest.StartsWith('"')) { $rest = $rest.Substring(1) }
        }
        if (-not [string]::Equals($rest, $expected[$name], [System.StringComparison]::Ordinal)) {
            $failures += "${name}: the rest is [$rest], expected [$($expected[$name])]"
        }
        if ($failures.Count -gt 0 -and $failures[-1].StartsWith("${name}:")) { $failures += "${name}: raw [$raw]" }
    }
    if ($failures.Count -gt 0) { Fail ($failures -join '; ') }
}

# Setup, run, cleanup.

$results = [ordered]@{}
$certificates = @()
$binding = $false
$Root = $null
$Server = $null
$PlainServer = $null
try {
    Assert-PortFree $Port
    Assert-PortFree $PlainPort
    Add-Type -TypeDefinition $LongPathSource
    $Root = New-Root
    $tools = Join-Path $Root 'tools'
    New-Item -ItemType Directory -Path $tools | Out-Null
    $Installer = Join-Path $tools 'installer.exe'
    Add-Type -TypeDefinition $InstallerSource -OutputAssembly $Installer -OutputType ConsoleApplication -ReferencedAssemblies System.Web.Extensions
    $Debugger = Join-Path $tools 'debugger.exe'
    Add-Type -TypeDefinition $DebuggerSource -OutputAssembly $Debugger -OutputType ConsoleApplication
    Add-Type -TypeDefinition $ServerSource

    $tls = New-SelfSignedCertificate -DnsName 'localhost' -CertStoreLocation 'Cert:\LocalMachine\My' -NotAfter (Get-Date).AddDays(1)
    $SigningCertificate = New-SelfSignedCertificate -Type CodeSigningCert -Subject "CN=$Signer" -CertStoreLocation 'Cert:\LocalMachine\My' -NotAfter (Get-Date).AddDays(1)
    $OtherCertificate = New-SelfSignedCertificate -Type CodeSigningCert -Subject "CN=$OtherSigner" -CertStoreLocation 'Cert:\LocalMachine\My' -NotAfter (Get-Date).AddDays(1)
    $certificates += @($tls, $SigningCertificate, $OtherCertificate)
    foreach ($storeName in @('Root', 'TrustedPublisher')) {
        $store = New-Object System.Security.Cryptography.X509Certificates.X509Store $storeName, 'LocalMachine'
        $store.Open('ReadWrite')
        foreach ($certificate in $certificates) {
            if ($storeName -eq 'Root' -or $certificate -ne $tls) { $store.Add($certificate) }
        }
        $store.Close()
    }
    $output = netsh http add sslcert "ipport=0.0.0.0:$Port" "certhash=$($tls.Thumbprint)" 'appid={5c3f9ab4-6f7e-4c39-9d36-2a8c1e0d7a61}' 2>&1
    if ($LASTEXITCODE -ne 0) { throw "netsh http add sslcert failed: $output" }
    $binding = $true

    foreach ($name in $Scenarios) {
        if (-not $Tests.Contains($name)) { $results[$name] = 'ERROR: no scenario'; continue }
        # Each scenario serves from its own case directory.
        $caseRoot = Join-Path $Root $name
        New-Item -ItemType Directory -Path (Join-Path $caseRoot 'served') -Force | Out-Null
        $served = Join-Path $caseRoot 'served'
        $Server = New-Object NacreFixtureServer $Prefix, $served, $Prefix, $PlainPrefix
        $Server.Start()
        $PlainServer = New-Object NacreFixtureServer $PlainPrefix, $served, $Prefix, $PlainPrefix
        $PlainServer.Start()
        try {
            & $Tests[$name]
            $results[$name] = 'PASS'
        } catch {
            $message = $_.Exception.Message
            if ($message.StartsWith('ASSERT: ')) { $results[$name] = 'FAIL: ' + $message.Substring(8) }
            else { $results[$name] = "ERROR: $message at $($_.InvocationInfo.PositionMessage)" }
        } finally {
            $Server.Stop()
            $Server = $null
            $PlainServer.Stop()
            $PlainServer = $null
        }
        Write-Host ("{0,-16} {1}" -f $name, $results[$name])
    }
} finally {
    if ($Server) { $Server.Stop() }
    if ($PlainServer) { $PlainServer.Stop() }
    if ($Root) {
        Get-ChildItem -LiteralPath $Root -Recurse -File -Filter '*.pids' -ErrorAction SilentlyContinue | ForEach-Object {
            Get-Content -LiteralPath $_.FullName | ForEach-Object { Stop-Process -Id ([int]$_) -Force -ErrorAction SilentlyContinue }
        }
        Get-ChildItem -LiteralPath $Root -Recurse -File -Filter '*.json' -ErrorAction SilentlyContinue |
            Where-Object { $_.Directory.Name -eq 'markers' } | ForEach-Object {
                $marker = Read-Json $_.FullName
                Stop-Process -Id ([int]$marker.pid) -Force -ErrorAction SilentlyContinue
            }
    }
    Remove-FixtureRegistry
    if ($binding) { netsh http delete sslcert "ipport=0.0.0.0:$Port" | Out-Null }
    foreach ($storeName in @('Root', 'TrustedPublisher', 'My')) {
        $store = New-Object System.Security.Cryptography.X509Certificates.X509Store $storeName, 'LocalMachine'
        $store.Open('ReadWrite')
        foreach ($certificate in $certificates) { $store.Remove($certificate) }
        $store.Close()
    }
}

$failed = @($Scenarios | Where-Object { $results[$_] -ne 'PASS' })
$missing = @($Scenarios | Where-Object { -not $results.Contains($_) })
if ($missing.Count -gt 0) { Write-Host "not run: $($missing -join ', ')" }
if ($failed.Count -gt 0 -or $missing.Count -gt 0) {
    Write-Host "failed: $($failed -join ', ')"
    exit 1
}
Write-Host "passed: $($Scenarios.Count) scenarios"
exit 0
