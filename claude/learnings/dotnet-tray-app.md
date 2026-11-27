# .NET Windows Tray App Learnings

Practical patterns from building Windows system tray apps (url-cleaner, achievement-overlay) with .NET 10, WinForms tray lifecycle, WPF overlay windows, and filesystem-based detection. Everything here is general-purpose.

## Project Structure

Flat `src/` layout for small single-feature apps — no nested folders. Solution file uses modern `.slnx` format.

```
project-name.slnx
config/
  default.json              — default settings, copied to output as config.json
  deploy.env                — deploy settings, committed (DEPLOY_TYPE=dotnet)
src/
  ProjectName.csproj
  Program.cs
  Logger.cs
  AppConfig.cs
  TrayApplicationContext.cs
  Assets/                   — embedded resources (icons, sounds)
tests/
  ProjectName.Tests.csproj
```

**Multi-feature apps**: once you have two+ independent features (each with its own windows, coordinators, state), group per-feature files into `src/Features/<FeatureName>/`. Keep shared infrastructure (AppConfig, Logger, GlobalHotkey, AppUtilities, TrayApplicationContext, Program) at `src/` root. Each feature exposes a single coordinator class (`<FeatureName>Feature.cs`) that the tray context wires in. This keeps grep-finding easy and scales without restructuring when a new feature lands.

**GlobalHotkey digit parsing gotcha**: `Enum.TryParse<Keys>("0")` succeeds as `Keys.None` (integer 0), not `Keys.D0` (48). When parsing hotkey strings like `Ctrl+Shift+0`, check `char.IsDigit` **before** `Enum.TryParse`, and map digit chars explicitly to `Keys.D0 + digit`.

**`AllowsTransparency="True"` overlay is a perf trap**: A per-pixel-transparent topmost overlay (for things like a hollow frame or a grid overlay where only some pixels are opaque) creates a layered window (`WS_EX_LAYERED`) that DWM participates in composition for. A ~1MP layered window causes noticeable UI lag on **every topmost Z-order disturbance** — which includes focus changes between fields in a sibling topmost dialog. Symptoms: tabbing between adjacent TextBoxes in the tool dialog feels sluggish even though the commit path is a no-op.

For hollow-rectangle overlays (frames, selection boxes, borders), use **4 thin opaque borderless topmost windows** (one per edge) instead of one transparent one. Each edge window is ~2px thick, no `AllowsTransparency`, solid `Background`. Click-through via `WS_EX_TRANSPARENT | WS_EX_NOACTIVATE` P/Invoke on `SourceInitialized`. Matches what AutoHotkey does for the same problem and is orders of magnitude cheaper. Reserve `AllowsTransparency="True"` for cases where you genuinely need per-pixel alpha (semi-transparent content, anti-aliased curves over arbitrary backgrounds).

**Dialog `SizeToContent="WidthAndHeight"` with TextBox focus visuals**: each LostFocus can nudge measured size by a sub-pixel, triggering a window resize and any `SizeChanged` handlers. If a `SizeChanged` handler does anything non-trivial (e.g. repositions another window), it fires on every field-to-field tab. Prefer explicit `Width`/`Height` for dialogs whose content shape doesn't actually change. Only use `SizeToContent` if you truly need auto-sizing.

**State-save on UI thread**: `File.WriteAllText` to any path can take 50-500ms under Windows Defender real-time scan. If the save is triggered by UI events (field commit, etc.), route it off the UI thread. A `ContinueWith` chain on `Task.CompletedTask` guarded by a small lock gives you ordered async writes without the thread-pool queue-race problems of bare `Task.Run`.

**Mysterious TextBox focus lag = third-party input hooks**: If a WPF (or WinForms) TextBox feels noticeably laggy on focus changes — click→focus taking 100-200ms with no visible cost in any event handler — suspect a global input assistant installed on the user's system. Known offenders: **Grammarly**, other writing assistants, some password managers, some IMEs. They subclass edit controls globally and run their own analysis before the focus event reaches user code, which is invisible to any instrumentation you add.

Symptoms that point at this (rather than at something in your code):
- `PreviewMouseDown` → `LostFocus`/`GotFocus` completes in <5ms in your logs, but the user still perceives lag
- "click→idle" round-trip (queue a callback at `DispatcherPriority.ApplicationIdle`) is variable — sometimes 3ms, sometimes 200ms
- WPF render tier is 2 (full HW acceleration), so rendering isn't at fault
- Microsoft's own Q&A has [the exact same symptom](https://learn.microsoft.com/en-us/answers/questions/1051205/how-to-fix-the-bad-performance-of-the-wpf-textbox) reported with lag on "some machines but not others"

Before rewriting UI or blaming WPF, **ask the user what they have installed that hooks into text input**. Grammarly is the single most common culprit. Pausing/quitting it should instantly make the dialog snappy. Also set `SpellCheck.IsEnabled="False"` explicitly on TextBoxes for defense (default is false but explicit shuts off any code path that touches `HKCU\Software\Microsoft\Spelling\Dictionaries` — stale entries there cause a separate but related slowdown).

## .csproj Configuration

```xml
<OutputType>WinExe</OutputType>
<TargetFramework>net10.0-windows</TargetFramework>
<UseWindowsForms>true</UseWindowsForms>     <!-- NotifyIcon, tray lifecycle -->
<UseWPF>true</UseWPF>                       <!-- only if overlay windows needed -->
<Nullable>enable</Nullable>
<ImplicitUsings>enable</ImplicitUsings>
```

**WinForms + WPF hybrid**: When both are enabled, `System.Drawing` is auto-imported globally and conflicts with WPF types (Point, Color, Size, Pen, FontStyle). Fix with:
```xml
<Using Remove="System.Drawing" />
```
Then add `using System.Drawing;` explicitly only in files that need it (e.g. TrayApplicationContext).

**Embedded resources** use `LogicalName` for clean resource names:
```xml
<EmbeddedResource Include="Assets\icon.ico" LogicalName="ProjectName.icon.ico" />
```

**Ship config.json** by copying `config/default.json` to output:
```xml
<None Include="..\config\default.json" Link="config.json" CopyToOutputDirectory="PreserveNewest" CopyToPublishDirectory="PreserveNewest" />
```

## Entry Point (Program.cs)

```csharp
[STAThread]
static void Main()
{
    using var mutex = new Mutex(true, "AppName_SingleInstance", out var isNew);
    if (!isNew) return;

    Application.EnableVisualStyles();
    Application.SetCompatibleTextRenderingDefault(false);
    Application.SetHighDpiMode(HighDpiMode.SystemAware);

    // Only needed if using WPF overlay windows within WinForms lifecycle
    if (System.Windows.Application.Current == null)
        new System.Windows.Application { ShutdownMode = System.Windows.ShutdownMode.OnExplicitShutdown };

    Application.Run(new TrayApplicationContext());
}
```

- `[STAThread]` required for WinForms
- Named `Mutex` for single-instance enforcement
- `OnExplicitShutdown` prevents WPF from killing the app when overlay windows close

## Logging

Static `Logger` class — no callbacks, no DI, components call `Logger.Info/Warn/Error` directly. Simple `StreamWriter` with auto-flush. Initialize in `TrayApplicationContext` constructor, close in `Dispose`.

```csharp
public static class Logger
{
    private static StreamWriter? _writer;
    public static void Init() { _writer = new StreamWriter(logPath, append: false) { AutoFlush = true }; }
    public static void Info(string message) => Write("INFO", message);
    public static void Warn(string message) => Write("WARN", message);
    public static void Error(string message) => Write("ERROR", message);
    public static void Close() { _writer?.Dispose(); _writer = null; }
    private static void Write(string level, string message) =>
        _writer?.WriteLine($"[{DateTime.Now:yyyy-MM-dd HH:mm:ss}] [{level}] {message}");
}
```

**Why static over callbacks**: Eliminates 10+ `Action<string>` callback parameters threaded across component constructors. For a small single-process app, the simplicity outweighs testability concerns.

**Conventions**:
- Quote paths in log messages with single quotes for readability in log viewers
- Use `[WARN]` for config issues that degrade functionality, `[ERROR]` for fatal startup issues
- Log the full config on startup for diagnostics

**Version logging**: Use `AssemblyInformationalVersionAttribute` which is set by `-p:Version=` during CI release builds. Strip the `+commitHash` suffix. Show `dev version` for local builds:

```csharp
var infoVersion = typeof(T).Assembly
    .GetCustomAttribute<AssemblyInformationalVersionAttribute>()?.InformationalVersion?.Split('+')[0];
var versionLabel = infoVersion != null && infoVersion != "1.0.0" ? $"v{infoVersion}" : "dev version";
```

## AppConfig Pattern

**Single source of truth**: `config/default.json` ships as `config.json` next to the exe. No embedded defaults, no merging, no auto-creation. `SettingsData` class has no hardcoded defaults — all properties default to zero/empty.

**Load behavior**:
- File exists → deserialize and validate
- File missing → throw `FileNotFoundException` (app exits with error dialog)
- File has invalid JSON → throw `JsonException` (app exits with error dialog)
- File has invalid values → throw `InvalidOperationException` (app exits with error dialog)

**Validation**: Check required fields after deserialization. String fields: non-empty. Int fields: positive. Directory fields: must exist on disk. Collect all errors and report together:

```csharp
private static void Validate(SettingsData settings)
{
    var errors = new List<string>();
    if (string.IsNullOrWhiteSpace(settings.SomePath)) errors.Add("'somePath' is missing or empty");
    else if (!Directory.Exists(ExpandEnvironmentVariables(settings.SomePath)))
        errors.Add("'somePath' directory does not exist");
    if (settings.SomeCount <= 0) errors.Add("'someCount' is missing or invalid");
    if (errors.Count > 0)
        throw new InvalidOperationException("Invalid config: " + string.Join("\n", errors));
}
```

**Note on directory validation in tests**: Directory existence checks in `Validate()` break tests that use fake paths. Move directory checks to `TrayApplicationContext` (after config loads, before components start) so tests can use `AppConfig` with nonexistent paths. Or ensure tests create the directories they reference.

**Hot-reload**: Check `File.GetLastWriteTimeUtc()` on property access. Double-checked locking. On malformed/locked file, keep last good config without advancing the timestamp (so it'll retry).

**UpdateConfigValue**: Read-modify-write with `Dictionary<string, JsonElement>`. On failure throw a dedicated exception (e.g. `ConfigSaveException`, wrapping the `IOException`, `UnauthorizedAccessException` or `JsonException`) before the new value reaches memory, so memory always matches the file. Logging a warning and updating memory anyway lets the app report the setting saved and run on it, and it reverts silently on the next restart. Catch `UnauthorizedAccessException` alongside `IOException`: it is not a subclass, so a read-only config escapes an `IOException`-only catch. Throw rather than write when the existing file does not parse, since writing over it keeps only the keys being saved. Each caller reports the failure where the user acted: the settings dialog shows a message box and logs at Error, a background write logs at Warn and carries on. Worked example: `AppConfig.UpdateConfigValues` in the achievement-overlay repo.

**Config file naming**: `config.json` next to the exe. CamelCase in JSON via `JsonNamingPolicy.CamelCase`.

**Registry auto-start**:
```csharp
const string RunKey = @"SOFTWARE\Microsoft\Windows\CurrentVersion\Run";
Registry.CurrentUser.OpenSubKey(RunKey, writable: true);
key.SetValue(AppName, $"\"{exePath}\"");
```
Get `exePath` from `Environment.ProcessPath`, **not** `Assembly.GetExecutingAssembly().Location`: the latter returns `""` in a single-file / self-contained publish (the compiler flags it as `IL3000` — but only during `PublishSingleFile`, so a plain `dotnet build` won't warn and it slips through until a release build), which would write an empty Run-key path. `Environment.ProcessPath` is the running executable's path in every publish mode; guard the (practically-never) null with `?? throw`.

## Error Dialogs

Use `TaskDialog` (not `MessageBox`) for startup errors — supports expandable details section showing the log file content:

```csharp
var page = new TaskDialogPage
{
    Heading = "Config file is invalid",        // High-level reason
    Text = "'gamesPaths' is missing or empty",  // Specific detail
    Icon = TaskDialogIcon.Error,
    Caption = "App Name",
    Buttons = { TaskDialogButton.OK }
};
if (!string.IsNullOrEmpty(logContent))
    page.Expander = new TaskDialogExpander
    {
        Text = logContent,
        CollapsedButtonText = "Details",
        ExpandedButtonText = "Details",
        Position = TaskDialogExpanderPosition.AfterFootnote  // Separator line above details
    };
TaskDialog.ShowDialog(page);
```

**Pattern**: Log the detailed error first (`Logger.Error`), close the logger (`Logger.Close()`), read the log file, show dialog with expandable log, then `Environment.Exit(1)`. Extract into a `ShowConfigError(heading, detail)` helper to reuse across config validation, path checks, and game detection.

**Dialog text guidelines**: Heading is the category (no period). Detail is the specific issue. Don't put full file paths in the dialog — those go in the log. Separate multiple errors with newlines.

## TrayApplicationContext Pattern

Inherits `ApplicationContext`. Manages `NotifyIcon` with `ContextMenuStrip`.

**Early exit fields**: Constructor has early `return` paths (config error, missing paths). Fields assigned after those paths use `= null!` to suppress CS8618 nullable warnings — the process exits before they'd be accessed.

**Menu item patterns**:
- **Checkbox with persist**: `CheckOnClick = true`, `CheckedChanged` → `UpdateConfigValue`, revert on exception
- **Checkbox session-only**: `CheckOnClick = true`, `CheckedChanged` → set in-memory flag
- **Checkbox with registry**: `CheckedChanged` → `SetStartWithWindows()`, revert on exception
- **Open config**: `Process.Start("explorer.exe", $"/select,\"{path}\"")`
- **Shortcut display**: `ShortcutKeyDisplayString` property for right-aligned shortcut text

**Icon management**: Active icon + grayscale paused variant. Pixel-by-pixel luminance conversion (0.299R + 0.587G + 0.114B). `Icon.FromHandle` doesn't own the HICON — must `DestroyIcon` via P/Invoke after cloning.

**Dispose order**: Hide tray icon → dispose tray → dispose components → dispose icons → close logger.

## WPF Overlay Windows

**Transparent topmost borderless window**:
```xml
WindowStyle="None" AllowsTransparency="True" Background="Transparent"
Topmost="True" ShowInTaskbar="False" ShowActivated="False"
SizeToContent="WidthAndHeight"
```

**`WS_EX_NOACTIVATE` topmost windows get demoted** — they never participate in foreground activation, so over time (new windows opening, other apps gaining focus) they can drop below normal windows even though they're flagged topmost. Setting `Topmost=true` once at creation isn't enough. Re-assert explicitly via `SetWindowPos(hwnd, HWND_TOPMOST, ...)` on `Show()` and on every geometry update (SetWindowPos is cheap; drag updates happen at frame rate but don't cause noticeable overhead). `HWND_TOPMOST = new IntPtr(-1)`. Use `SWP_NOACTIVATE` so the re-assertion doesn't steal focus.

**Avoid shadowing Window.Show()**: Name custom show methods `ShowNotification()`, `ShowRecent()`, etc. — not `Show()` which hides the base `Window.Show()`.

**Uniform scaling, not per-element fractions**: scaling only the window width + icon while fonts stay a fixed point size makes the *same* content lay out differently per resolution (more whitespace / different wrapping on bigger screens — "same font, different layout"). Instead lay the popup out at ONE fixed design size (icon, fonts, paddings, text-wrap width all fixed DIP) and scale the whole thing uniformly via a `ScaleTransform` set as the root element's `LayoutTransform`; derive the scale from one display dimension (e.g. `displayLogicalWidth * 0.15 / baseDesignWidth`, clamped to ~[0.75, 2.5]). Font/icon/spacing then scale together → identical layout, only overall size changes. WPF applies the monitor's DPI on top automatically.
- Use a fixed `Width` (not `MaxWidth`) on the text blocks so every popup is the same width regardless of text length — with `MaxWidth`, `SizeToContent` shrinks short-text popups, so widths vary between notifications.
- Margin/slide can stay screen-relative; only the content box needs the fixed-design + uniform-scale treatment.

**Animation**: `TranslateTransform` for slide, `Opacity` for fade. CubicEase for slide-in, linear for fade. Use `DispatcherTimer` for hold duration.

**Multi-monitor with mixed DPI — fundamental WPF limitation first**: WPF renders a window at **one** DPI at a time. When a window crosses a mixed-DPI boundary, it renders at one monitor's DPI and DWM bitmap-stretches the overflow on the other monitor. There is no mode in which parts of the same window render at different DPIs — not in SystemAware, not in PerMonitorV2, not in DpiUnaware. Accept that some kind of visual discontinuity at the boundary is unavoidable and pick the least-bad tradeoff; don't promise users "gradual per-monitor rendering" because WPF can't deliver it.

**Picking the DPI mode**:
- `SystemAware`: app uses primary DPI everywhere, DWM virtualizes secondaries. Works for notification-style apps that live on one monitor. *Breaks* when you have a frame window following a dialog window — DWM virtualization makes the dialog's logical rect stop matching its visible rect on non-primary monitors, so the frame visibly detaches.
- `PerMonitorV2`: each window uses its current monitor's DPI, content stays crisp. A window's physical size changes when it crosses the boundary (WPF auto-handles `WM_DPICHANGED` by preserving DIPs → new physical size). This is what File Explorer does. Right default for anything beyond a single notification popup.

**Fighting WPF's DPI events creates oscillation**: Any handler that restores a window's position after `WM_DPICHANGED` can put the window back on the previous monitor, causing the OS to fire `WM_DPICHANGED` again → infinite loop. Symptom: window flickers between two sizes when its center hovers near the boundary. Corollary: only restore **size** in a DPI handler, never position; and even for size, prefer swallowing the message outright over overriding after the fact.

**Swallow `WM_DPICHANGED` for fixed-physical-size decorative windows**: For overlays whose physical pixel size must stay constant (screenshot frames, rulers, crosshairs) and whose content is DPI-insensitive (solid colors, simple shapes), swallow the message via an `HwndSource` hook:
```csharp
HwndSource.FromHwnd(hwnd)?.AddHook((IntPtr h, int msg, IntPtr wp, IntPtr lp, ref bool handled) =>
{
    const int WM_DPICHANGED = 0x02E0;
    if (msg == WM_DPICHANGED) handled = true;
    return IntPtr.Zero;
});
```
WPF then stays at its original render DPI for the window's whole lifetime. DWM bitmap-stretches on other monitors, which is imperceptible for solid colors. No oscillation since nothing triggers re-evaluation of the window's monitor.

**DPI source matters: WPF's render DPI vs OS monitor DPI**: `VisualTreeHelper.GetDpi(window)` returns **WPF's** current render DPI for the window. `MonitorFromWindow` + `GetDpiForMonitor` returns the **OS's** view of the window's current monitor DPI. Normally these agree. They diverge when you've swallowed `WM_DPICHANGED` — WPF's is stuck at creation-time, OS's reflects reality. When converting physical pixels to DIPs for content (BorderThickness, StrokeThickness, child positions), use **WPF's** — otherwise DIPs × WPF's stale render DPI produces physical pixels thicker than intended, and a border drawn inside-the-rect bleeds into whatever's inside (visible in screenshots).

**Positioning in physical pixels**: In PerMonitorV2, `SetWindowPos` coordinates are physical virtual-screen pixels regardless of any window's DPI state — use it when you need pixel-exact placement across monitors. Force HWND creation with `WindowInteropHelper.EnsureHandle()` so `SetWindowPos` can place the window before `Show()` (avoids a flash at whatever `Left`/`Top` you initialized the Window with).

**`Window.Left/Top` are in the target monitor's own DIPs, not the primary's**: to place a WPF window snug on the foreground window's monitor via `Left/Top` (without `SetWindowPos`), take that monitor's physical work area (`Screen.FromHandle(GetForegroundWindow()).WorkingArea`, physical px under PerMonitorV2) and divide by **that monitor's own** DPI scale — not the primary's. Verified empirically: a `Left`/`Top` you set lands at `physical = value × that-monitor-scale`. The common bug is converting with the primary scale (`PrimaryScreen.Bounds.Height / SystemParameters.PrimaryScreenHeight`), which only matches when the foreground monitor *is* the primary; on a different-DPI secondary the window lands off by the scale ratio. Once the work-area rect is in the target monitor's DIPs, measured `DesiredSize`/`ActualHeight` (DIP-nominal) combine directly — **no** ratio conversions. If you find yourself multiplying sizes by a primary↔target ratio, the rect is in the wrong space.

**Get a monitor's scale with `GetDpiForMonitor`, not `GetDpiForWindow`**: `GetDpiForWindow(hwnd)` returns DPI per the *queried window's process* DPI-awareness — a foreground game/app that's only system-DPI-aware reports the system DPI, not the monitor's actual zoom (symptom: the value doesn't change between monitors). `GetDpiForMonitor(MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST), MDT_EFFECTIVE_DPI, out dpiX, out _)` (shcore.dll) returns the monitor's real effective scale regardless of any process's awareness; `scale = dpiX / 96.0`.

**Don't over-engineer layered vs opaque windows**: An old instinct to avoid `AllowsTransparency="True"` for perf ("DWM recomposites on every topmost-Z disturbance") is real but usually negligible. A single transparent topmost window with a `Border` + a couple of `Line` shapes is simpler, more correct, and fast enough — don't break it into four opaque edge windows just to avoid a layered surface. Go 4-opaque only if profiling shows actual DWM cost.

**Measurement before show**: `window.Measure()` before the window is in the visual tree returns `DesiredSize` **(0,0)** — width *and* height, not just height (a `desiredW=0` in logs is the tell). Three ways to get a real size for pre-Show placement: (a) measure the **content element** (e.g. the root `Border`) instead of the `Window` — its `DesiredSize` *does* include its own `LayoutTransform` scale and is reliable before Show; (b) if a dimension is fixed/deterministic (all content fixed-width), just compute it (`baseWidth × scale`) and skip the measure; (c) `Dispatcher.BeginInvoke` at `DispatcherPriority.Loaded` after `Show()` to read `ActualHeight`/`ActualWidth` and correct position. **Smell:** two placement paths that each fall back differently when the discarded measure is 0 will silently diverge (one applied the scale to its fallback, the copy-pasted sibling didn't → different on-screen position) — share one placement helper instead.

**Cascade display**: When showing multiple windows sequentially, track the active `DispatcherTimer` and stop it in `Dismiss()` to prevent orphaned windows appearing after dismiss.

## Global Hotkey (Win32)

```csharp
RegisterHotKey(hWnd, id, MOD_CONTROL | MOD_SHIFT | MOD_NOREPEAT, vk);
```

- Hidden `NativeWindow` subclass receives `WM_HOTKEY` (0x0312) via `WndProc`
- Parse hotkey strings like "Ctrl+Shift+H" → modifiers + Keys enum
- Validate `vk != 0` before calling `RegisterHotKey` (invalid key names parse to 0)
- `MOD_NOREPEAT` prevents auto-repeat spam
- Registration can fail if key combo is taken — degrade gracefully (show menu item without shortcut)
- For toggle actions, add debounce guard (ignore within 1 second of show) to prevent WM_HOTKEY re-entrancy during message pump processing

## FileSystemWatcher

- Set `InternalBufferSize = 32768` (default 8192 can overflow under load)
- Subscribe to `Error` event for overflow detection
- Debounce change events (100ms) — FSW fires multiple times per write
- Use `ConcurrentDictionary<string, CancellationTokenSource>` for per-file debounce
- Retry on `IOException` (file locked by game writing) with async delay

**A filename `Filter` does not fire on bare directory creation**: a watcher with `Filter = "data.json"` (even with `IncludeSubdirectories = true`) only raises events for files matching that name — creating an empty subfolder raises nothing. To detect a new subdirectory appearing (e.g. a per-id folder created by another process), add a *second* `FileSystemWatcher` with `NotifyFilter = NotifyFilters.DirectoryName` and handle its `Created` event. Both watchers can share the same root and disposal list.

**Subscribe `Renamed`, not just `Changed` + `Created`.** A writer that saves atomically — write `x.tmp`, then move it over `x` — raises **`Renamed`** on the destination and *neither* of the other two. A watcher missing that handler sees nothing: no event, no exception, no log line, indistinguishable from "the feature doesn't work". `RenamedEventArgs` derives from `FileSystemEventArgs`, so one handler takes all three:

```csharp
watcher.Changed += OnFileChanged;
watcher.Created += OnFileChanged;
watcher.Renamed += OnFileChanged;   // temp-file-plus-rename saves
```

Verified live: `mv -f x.tmp x` over the watched file was picked up only after adding the third line, and the existing debounce collapsed the overlapping events into exactly one notification.

**Last-write-time alone is a weak change check.** Skipping a file whose `LastWriteTimeUtc` matches the last seen value is the obvious debounce companion, but Windows can defer the timestamp update for a file the writer still holds open — so a real change is hard-skipped and every record in it is lost silently. Compare length too; it costs one extra field:

```csharp
var info = new FileInfo(path);
var stamp = (info.LastWriteTimeUtc, info.Length);
if (_lastSeen.TryGetValue(path, out var last) && stamp == last) return false;
```

Whatever the check, log the skip at **warn** — when it misfires, that line is the only evidence of why nothing happened.

## Testing

xUnit with `Microsoft.NET.Test.Sdk`. Test project mirrors main project's `UseWindowsForms`/`UseWPF` settings. Must add `using Xunit;` explicitly (not auto-imported).

**Test config pattern**: Internal constructor on `AppConfig` accepting custom settings path. Tests create temp directories for all paths (including `gseSavesPath`) — never rely on machine-specific directories like `%appdata%\GSE Saves` existing.

**Test helpers**: Builder methods with optional named parameters for readable test config construction.

**A local "0 Warning(s)" proves less than it looks — two independent reasons.** Both bit at once on one release, where a `CS8625` in test code reached CI as a build annotation after the tag was already pushed:

1. `dotnet build src/App.csproj` **never compiles the test project**, so warnings living in tests are invisible to it. Build the *test* project instead — it pulls the app in through its `ProjectReference`, so one invocation covers both. And `dotnet test` filtered to its pass/fail line hides the warnings it did print.
2. **MSBuild skips analysis for unchanged projects**, so a second build of untouched code reports `0 Warning(s)` even though the warning is still there. Any warning gate needs `--no-incremental` or it goes green on its second run regardless.

A pre-commit gate that actually holds:

```bash
dotnet build tests/App.Tests.csproj -c Release --no-incremental -warnaserror
dotnet test  tests/App.Tests.csproj -c Release --no-build
```

Adopt it only against a measured-clean baseline, and prove it fails by reintroducing a real warning — a gate never seen to fail is a gate not known to work.

## Deploy

Global deploy script at `~/.claude/skills/deploy/scripts/deploy.sh`, reached through the deploy skill's `run.sh` when the committed `config/deploy.env` says `DEPLOY_TYPE=dotnet`. It installs to `C:/Programs/<assembly name>` unless `INSTALL_DIR` names another folder. Script: stop process → clean publish dir → `dotnet publish` → clean install dir → copy → optionally launch → verify running. The `deploy` shell function runs it from any subdirectory, and `deploy 0` skips the launch; `~/.claude/learnings/shell-environment.md` has the function.

Deploy target is flat files only (`rm -f`, not `rm -rf`) — embed all resources to avoid subdirectories in output.

## .gitignore

```
bin/
obj/
publish/
.claude/settings.local.json
docs/*
!docs/plans/
!docs/screenshots/
scripts/             # dev/test scripts
```

## GitHub Actions CI/CD

Windows-only projects (`net10.0-windows` with WinForms/WPF) require `windows-latest` runner. Workflow at `.github/workflows/build.yml`:

**Build/test on every push and PR**, installing the SDK that `global.json` pins rather than the newest `10.x`: analyzers ship with the compiler, so a newer feature band can fail a build the local one passed (see `dotnet-analyzers-and-format.md`):
```yaml
runs-on: windows-latest
steps:
  - uses: actions/checkout@v4
  - uses: actions/setup-dotnet@v4
    with: { global-json-file: global.json }
  - run: dotnet restore
  - run: dotnet build -c Release --no-restore
  - run: dotnet test tests/ -c Release --no-restore
```

**Release on version tags** (`v*`): Publish self-contained (single exe) and framework-dependent variants, package as zips, create GitHub Release with `gh release create --generate-notes`. The release job runs on `ubuntu-latest` (just downloads artifacts and calls `gh`), only the build job needs Windows.

**Zip the framework-dependent publish folder whole, never a list of file names.** Unlike the single-file build, the framework-dependent publish leaves each NuGet dependency as a loose DLL beside the app. A `Compress-Archive -Path app.exe, app.dll, app.deps.json, …` list written before the first package was added silently drops it: the zip still starts, the tray app runs, and the host throws `FileNotFoundException: Could not load file or assembly '<Package>'` only when a method using that package is first JIT-compiled. One project shipped seven releases that way, with its setup wizard's 7z extract broken for every framework-dependent user. Package the folder minus symbols instead:

```powershell
Get-ChildItem publish/framework-dependent -Exclude *.pdb |
  Compress-Archive -DestinationPath "publish/App-$version-framework-dependent-win-x64.zip"
```

To check a shipped zip without clicking through the UI, load its DLL into PowerShell 7 (which runs on current .NET, e.g. .NET 10 for pwsh 7.6) and invoke the method that uses the package by reflection, with arguments that fail harmlessly: `[Reflection.Assembly]::LoadFrom(...)`, then `GetMethod('<Name>', 'NonPublic,Static').Invoke(...)`. A missing DLL surfaces as the `FileNotFoundException` naming the assembly; with the DLL copied in, the same call fails further on (e.g. `DirectoryNotFoundException` for a bogus path), which is the control showing the probe reached the dependency.

**Version from tag**: Strip `v` prefix from tag name:
```yaml
- if: startsWith(github.ref, 'refs/tags/v')
  shell: bash
  run: echo "VERSION=${GITHUB_REF_NAME#v}" >> "$GITHUB_ENV"
- run: dotnet publish src/ -c Release -r win-x64 --self-contained true -p:PublishSingleFile=true -p:Version=${{ env.VERSION }}
```

## Multi-size ICO Files

Windows tray icons need multiple sizes: 16x16 (tray), 32x32 (alt-tab), 48x48 (taskbar large), 256x256 (explorer). Generate with Pillow:

```python
icons = [img.resize(s, Image.LANCZOS) for s in [(16,16), (32,32), (48,48), (256,256)]]
icons[0].save("icon.ico", format="ICO", sizes=sizes, append_images=icons[1:])
```

Hand-crafted pixel art at small sizes looks better than downscaled from large images. Use `Image.LANCZOS` for quality downscaling.

## A native-looking WPF settings window (.NET 9+)

**`ThemeMode="System"` on the `Window` gives Fluent control styles, OS light/dark and the user's
accent colour for free.** It compiles clean on .NET 10 with no experimental-API suppression. It is
the difference between "WPF app" (Aero-era combo boxes) and something that passes for a Windows 11
dialog, and it is one attribute. Probe it with a throwaway window before designing around it.

It styles the *controls*; it has no opinion about chrome you invent — page background, setting
"cards", a nav rail. Define those few brushes yourself and pick light/dark from
`HKCU\Software\Microsoft\Windows\CurrentVersion\Themes\Personalize\AppsUseLightTheme` (`0` = dark).

**WPF has no toggle switch and no number box.** A toggle is ~25 lines: a `ToggleButton` `ControlTemplate`
of a rounded `Border` + an `Ellipse`, with an `IsChecked` trigger flipping the ellipse's
`HorizontalAlignment` and the border's `Background`. A number box is a `TextBox` plus two
`RepeatButton`s. Budget for these rather than assuming parity with WinForms/WinUI.

**Name collisions when the project also enables WinForms.** With WinForms implicit usings on, `Button`,
`ComboBox`, `ListBox`, `Slider`, `MessageBox`, `OpenFileDialog`, `KeyEventArgs` and `Orientation` are
all ambiguous. A block of `using Button = System.Windows.Controls.Button;` aliases at the top of the
WPF file is the tidiest fix.

**Animating a window's position: animate `Window.Top`, and hand the property back afterwards.** A
`TranslateTransform` (what a slide-in animation usually uses) only moves content *inside* the window —
it cannot reposition the window on screen. `Window.Top` is a DP, so `BeginAnimation(TopProperty, …)`
works, but a completed animation **holds** the property and every later `Top = x` silently does
nothing:

```csharp
var a = new DoubleAnimation(top, dur) { FillBehavior = FillBehavior.Stop };
a.Completed += (_, _) => { BeginAnimation(TopProperty, null); Top = top; };  // give it back
BeginAnimation(TopProperty, a);
```

Without that, a stack that repositions itself works exactly once and then freezes. Easing maps to
physics: constant acceleration from rest (a falling object) is `QuadraticEase` + `EasingMode.EaseIn`
(`s ∝ t²`); `EaseOut` starts fast and glides, which reads as sliding, not falling.

**A WPF `Window.Icon` needs an `ImageSource`**, not the `System.Drawing.Icon` the tray uses — decode
the embedded `.ico` with `BitmapFrame.Create(stream, …)`.

**Driving one from a headless harness:** top-level statements are not STA, so a `[STAThread] Main` is
required, and the harness must call `Application.SetHighDpiMode(HighDpiMode.PerMonitorV2)` exactly as
the real app does — otherwise every geometry reading is DPI-virtualized and invents bugs that aren't
there. Screenshot with `RenderTargetBitmap.Render(window)` (WPF has no `DrawToBitmap`).

**Fluent DataGrid selection.** With `ThemeMode="System"` the stock Fluent `DataGridCell` template paints selection on its own inner `Border`, whose `Background` is hardcoded `Transparent` and switched by an `IsSelected` trigger to `DataGridRowSelectedBackgroundThemeBrush`, with `DataGridRowSelectedForegroundThemeBrush` for the text. That brush is a solid accent colour (`SystemAccentColorDark1` in Light, `SystemAccentColorLight3` in Dark). The template reads neither the row's nor the cell's `Background`, and the row template has no selection trigger, so editing either property or the row template leaves the fill as it was; to restyle selection, override those two theme brushes in `DataGrid.Resources` or replace the cell template. No Fluent DataGrid template references `SystemColors.InactiveSelection*`: the grey selection on focus loss, and the fix of overriding `InactiveSelectionHighlightBrushKey` and `InactiveSelectionHighlightTextBrushKey`, belong to the classic `DataGridCell` template. Fluent registers its cell style only under the key `DefaultDataGridCellStyle`, which the DataGrid style applies through its `CellStyle` setter, and defines no implicit `{x:Type DataGridCell}` style. So only a `CellStyle` with `BasedOn="{StaticResource DefaultDataGridCellStyle}"` keeps the Fluent template, where the `InactiveSelection*` override has no effect. The usual `BasedOn="{StaticResource {x:Type DataGridCell}}"` misses the Fluent dictionary and resolves to the system theme's classic style and template: there the `InactiveSelection*` override is the one that works, and the `DataGridRowSelected*` brushes are never read.

## WPF Gotchas (from the screen-tools port)

**WPF dialog shown modelessly from WinForms `Application.Run` needs `ElementHost.EnableModelessKeyboardInterop` — or text input silently fails**: This is the single most disorienting bug in the WinForms-tray + WPF-overlay hybrid. Symptoms: a WPF dialog opens fine, textboxes accept focus (`GotKeyboardFocus` fires), `PreviewKeyDown` and `KeyDown` fire on every key, but `PreviewTextInput`/`TextInput` *never* fire, so letters and digits never appear in textboxes. Backspace and Delete still work because TextBox handles them in KeyDown without needing TextInput. Esc, Tab, arrow keys also work. It looks like a keyboard hook — Grammarly, TSF/`ctfmon`, IME, password manager — but it isn't. Killing every suspect process changes nothing. Disabling TSF via `InputMethod.IsInputMethodEnabled="False"` on the textbox style changes nothing.

The actual cause: WPF's input system requires a WinForms `IMessageFilter` bridge to receive WPF-bound keyboard messages from the WinForms message pump. WPF's `Application.Run` installs this bridge automatically; WinForms's `Application.Run` does not. Without it, `WM_KEYDOWN` reaches the WPF window's `WndProc` (so `KeyDown` fires), but `WM_CHAR` is not converted into a WPF `TextInput` event.

Fix — call **once per WPF window**, after `_dialog.Show()`:

```csharp
System.Windows.Forms.Integration.ElementHost.EnableModelessKeyboardInterop(_dialog);
```

The API name is misleading (it sounds WinForms-only); it's the canonical fix for any WPF Window opened modelessly from a WinForms host. Diagnostic to confirm: log `WidthBox.PreviewKeyDown` and `WidthBox.PreviewTextInput`. If KeyDown fires for letters but PreviewTextInput never does, this is the bug — don't go down the third-party-hook rabbit hole.

**ESC (or other system-level shortcuts) — `RegisterHotKey` if you need to catch them outside the focused window**: Once `EnableModelessKeyboardInterop` is wired up, `PreviewKeyDown` on the dialog catches Esc fine when the dialog has keyboard focus. Use Win32 `RegisterHotKey` only when you need the shortcut to fire even when something *else* (a child dialog like a folder picker, another app entirely) has focus. Trade-off: hotkey is captured system-wide while registered — so unregister it when modal child dialogs open (e.g. before `OpenFileDialog.ShowDialog()`) so the picker can dismiss with Esc, and re-register after.

**Dialog `ActualWidth` / `ActualHeight` is 0 before first render**: When computing initial window placement, `_dialog.ActualWidth` returns 0 until after the first layout pass. Options in order of preference:
1. Set explicit `Width`/`Height` in XAML and read them directly.
2. With `SizeToContent`, cache via `GetDialogWidth()` helper: prefer `ActualWidth` when populated, else `Measure(PositiveInfinity).DesiredSize.Width`, with a sensible fallback.
Beware of `Window.Show()` firing `LocationChanged` immediately — if handlers use `ActualWidth`, they get 0 and compute wrong positions (visible as "dialog ends up stacked wrong on first launch, correct after drag").

**`OpenFolderDialog` hides files by design**: `Microsoft.Win32.OpenFolderDialog` (.NET 8+) wraps `IFileDialog` with `FOS_PICKFOLDERS`, which inherently hides files. If users want to see files as context while picking a folder, fall back to `OpenFileDialog` with `CheckFileExists=false`, `ValidateNames=false`, and a placeholder `FileName`. Strip the filename on return: `Path.GetDirectoryName(dlg.FileName)`. Less clean UX but shows files.

**Animated `SolidColorBrush` can't be `Freeze()`d**: If you need to animate a brush's `Color` property (e.g., screenshot-taken flash), do NOT call `.Freeze()`. Frozen brushes are immutable; `BeginAnimation` silently does nothing. The animation also requires one brush shared across all elements that should pulse together — changing `Color` on the shared brush updates all bound `Background`s in one pass.

**Capture-without-hide for tools with UI outside the capture rect**: If your overlay UI (frame borders, dialog) is geometrically *outside* the rectangle being captured, skip the traditional hide-sleep-capture-show dance entirely. Just capture. Flash the border via a `ColorAnimation` for visual confirmation. Much better UX than the flicker of hide/show.

**`WindowStyle="None"` + drag-anywhere**: For frameless tool windows, implement drag via `MouseLeftButtonDown` on the Window:
```csharp
MouseLeftButtonDown += (s, e) => {
    if (e.OriginalSource is TextBlock or Border or Grid or Window) DragMove();
};
```
Guard on `OriginalSource` type so clicks on `TextBox`/`Button` aren't hijacked for drag. Labels (`TextBlock`), background `Border`, `Grid`, and the `Window` itself become drag regions; interactive controls work normally.

**`DragMove()` anchors on mouse-down position, not `GetCursorPos()` — warping the cursor before `DragMove` causes a first-tick composite shift**: WPF's `Window.DragMove()` sends `WM_SYSCOMMAND(SC_MOVE, 0)`. The default modal move loop captures its anchor from the mouse-message queue's last-known cursor position — which is the *mouse-down* position, not the live cursor. If you call `SetCursorPos` to warp the drag grip before `DragMove`, the loop applies an initial delta of `(warped − original)` on the first tick, sliding the window in the warp direction. Sending `WM_NCLBUTTONDOWN` directly with an explicit `MAKELPARAM(x, y)` as lParam doesn't override it either — the anchor still comes from the mouse queue. To warp the cursor and drag without a shift, bypass `DragMove` entirely:
```csharp
// On MouseLeftButtonDown:
_anchorOffsetX = warpX - currentWindowScreenX;  // in physical px
_anchorOffsetY = warpY - currentWindowScreenY;
SetCursorPos(warpX, warpY);
CaptureMouse();

// PreviewMouseMove (while captured):
GetCursorPos(out var pt);
Left = (pt.X - _anchorOffsetX) / dpi;
Top = (pt.Y - _anchorOffsetY) / dpi;

// PreviewMouseLeftButtonUp / LostMouseCapture:
if (IsMouseCaptured) ReleaseMouseCapture();
```
This also lets you hide the window (`Opacity = 0`) during drag while `LocationChanged` keeps firing — use `Opacity`, not `Hide()` / `Visibility.Hidden`, both of which call `ShowWindow(SW_HIDE)` and break the capture.

**`Opacity < 1` on a WPF `Window` requires `AllowsTransparency="True"` — otherwise the window renders as a black rectangle**. `WindowStyle="None"` is a prerequisite for `AllowsTransparency`. The fallback-to-black is because WPF can't composite partial opacity against Windows' normal chrome. Enabling `AllowsTransparency` has a known cost: ClearType is disabled (text falls back to grayscale antialiasing), and the window goes through `UpdateLayeredWindow` software composition instead of GDI. Fine for small dialogs; measurable at large sizes. See the `AllowsTransparency` overlay perf-trap note for when **not** to use it just as a general default.

**`Mouse.OverrideCursor = Cursors.None` lags visible update — use Win32 `ShowCursor(false)` before `SetCursorPos` for instant hide**: `OverrideCursor` internally calls `SetCursor(NULL)`, but Windows only re-evaluates the *displayed* cursor on the next `WM_SETCURSOR` message — which is triggered by `SetCursorPos` itself. So warping the cursor right after setting `OverrideCursor` still flashes the old cursor along the warp path before the override takes effect. Remedy: `ShowCursor(false)` forces the per-process display counter below zero immediately. Balance with `ShowCursor(true)` at the end (the counter is paired, not toggled). Use both together for belt-and-suspenders — `ShowCursor` for instant hide, `OverrideCursor = None` so any cursor-changing hit-tests during the drag stay hidden.

**Bottom-pivot resize for sizing-frame tools**: When the user adjusts frame dimensions and the dialog is anchored to a specific corner, make dimension changes pivot at that corner. E.g., dialog flush below frame → compute `interiorTop = dialog.Top - interiorHeight - borderThickness` on every sync. Width changes pivot at left, height changes pivot at bottom. This keeps the dialog's tether point stable during resize.

**`new FontFamily(@"C:\…\custom.ttf")` compiles, throws nothing, and draws the wrong font**: the `FontFamily(string)` constructor takes a family *name*, never a path — it never touches the disk. Give it a file path and WPF fails to resolve the "family", falls back, and renders whatever the fallback chain yields (measured on a real .ttf: **Arial** — neither the requested font nor the family the app had configured). No exception, no binding error, nothing in the output window. A file has to be addressed as a base URI plus the family name stored *inside* it, which only `Fonts.GetFontFamilies` can supply:

```csharp
var directory = Path.GetDirectoryName(Path.GetFullPath(fontFilePath))!;
var baseUri = new Uri(directory + Path.DirectorySeparatorChar);   // trailing separator required
var family = Fonts.GetFontFamilies(baseUri, Path.GetFileName(fontFilePath)).FirstOrDefault();
// family.Source is "./custom.ttf#Poppins" — assign it directly, it carries its own base URI
```

Use the **two-argument** overload. `Fonts.GetFontFamilies(Uri)` pointed at a folder enumerates every font file in it in no useful order, so "take the first" silently picks a neighbour — and a fonts folder holding more than one file is the normal case. Failure is an **empty sequence, not an exception**, for a `.ttc`, a corrupt file, or an unreadable folder, so treat "no families" as an expected result and log it rather than letting it look like success. Cache misses as well as hits (a miss costs a disk read, and this usually runs on the dispatcher just before something is drawn), and refuse UNC paths outright — enumeration blocks for as long as the share takes to answer.

**WPF `KeyEventArgs` / `MouseButtonEventArgs` ambiguity in hybrid apps**: With both `UseWindowsForms` and `UseWPF` enabled, `KeyEventArgs` and `MouseButtonEventArgs` types are ambiguous between the two namespaces. Either fully qualify (`System.Windows.Input.KeyEventArgs`) or add per-file `using` aliases. The `<Using Remove="System.Drawing" />` trick in the csproj only handles System.Drawing; it doesn't fix these.

## Fullscreen Selection Overlays

Patterns for implementing a fullscreen "select a rectangle on the screen" UI — the snipping-tool pattern — that need to (1) cover the whole virtual screen, (2) look transparent so the user can see what they're selecting, (3) receive mouse input across every pixel, and (4) track the cursor with low visible lag. All are harder than they look on modern Windows.

**DWM + `LWA_COLORKEY` hit-test override — colorkey is dead for "transparent but clickable" overlays**: On modern Windows with DWM composition, a layered window with `LWA_COLORKEY` treats key-colored pixels as click-through at the compositor level. This is **not** the same as `WS_EX_TRANSPARENT` — it applies even when that flag is absent, and it overrides `SetCapture`. Diagnostic confirming this: log `GetForegroundWindow() == Handle` and `GetCapture() == Handle` inside `Show()` — both can return true while mouse events still only fire on non-colorkey pixels. `AttachThreadInput` + `SetForegroundWindow` does not help because DWM hit-tests below the capture layer. Consequence: `LWA_COLORKEY` cannot be used for any overlay that needs to receive mouse input across its transparent pixels. The same applies to WinForms `Form.TransparencyKey` (which internally configures colorkey).

**`Form.TransparencyKey` also adds `WS_EX_TRANSPARENT`**: undocumented consequence — setting the property doesn't just configure color-keying, it also marks the window click-through at the hit-test layer. If you need colorkey without click-through, skip `TransparencyKey` and manually apply `WS_EX_LAYERED` via `CreateParams` override + call `SetLayeredWindowAttributes(hwnd, crKey, 0, LWA_COLORKEY)` in `OnHandleCreated`. (Though per the previous item, DWM still defeats you, so this mostly matters as documentation.)

**Screenshot-backdrop pattern**: The robust way to make a fullscreen overlay look transparent while keeping hit-testing normal is to **not** use transparency at all. In the overlay constructor:
```csharp
var vs = SystemInformation.VirtualScreen;
_backdrop = new Bitmap(vs.Width, vs.Height, PixelFormat.Format32bppPArgb);
using (var g = Graphics.FromImage(_backdrop))
{
    g.CopyFromScreen(vs.Left, vs.Top, 0, 0, vs.Size, CopyPixelOperation.SourceCopy);
    using var dim = new SolidBrush(Color.FromArgb(64, 0, 0, 0)); // optional "frozen" tint
    g.FillRectangle(dim, 0, 0, _backdrop.Width, _backdrop.Height);
}
```
Render the bitmap as the form's opaque background and draw the selection UI (crosshair, rectangle) on top. Trade-off: the screen appears frozen during overlay lifetime (video/animations don't update). Acceptable for most selection tools. This is what Windows Snipping Tool and most pro tools do.

**BitBlt via memory DC beats `Graphics.DrawImage`**: Cache the backdrop as a device-compatible `HBITMAP` selected into a memory DC once at startup; BitBlt from it in `OnPaint`:
```csharp
_memDc = CreateCompatibleDC(IntPtr.Zero);
_backdropHBitmap = _backdrop.GetHbitmap();
_oldBitmap = SelectObject(_memDc, _backdropHBitmap);
// In OnPaint:
var hdc = e.Graphics.GetHdc();
BitBlt(hdc, x, y, w, h, _memDc, x, y, SRCCOPY);
e.Graphics.ReleaseHdc(hdc);
```
Per-call overhead is microseconds. `Graphics.DrawImage` from a managed `Bitmap` is ~100-500μs per call due to GDI+ marshaling — noticeable at 60+ Hz mouse rate.

**Paint per-scanline of the update region, not per-`ClipRectangle`**: `e.ClipRectangle` is the **bounding rectangle** of all invalidated regions. When you invalidate two thin crosshair strips at opposite corners of the monitor, the bounding can be millions of pixels. Use `e.Graphics.Clip.GetRegionScans(new Matrix())` to get the actual rectangles making up the region and BitBlt each one separately. Critical detail: **read `Clip` before calling `GetHdc()`**. During an active HDC checkout (`GetHdc` → `ReleaseHdc`) the managed `Graphics` is locked and any property access throws `InvalidOperationException: "Object is currently in use elsewhere"`.

```csharp
var scans = e.Graphics.Clip.GetRegionScans(new Matrix());  // BEFORE GetHdc
var hdc = e.Graphics.GetHdc();
foreach (var s in scans) BitBlt(hdc, (int)s.X, (int)s.Y, (int)s.Width, (int)s.Height, _memDc, (int)s.X, (int)s.Y, SRCCOPY);
e.Graphics.ReleaseHdc(hdc);
```

**Mouse capture suppresses `WM_SETCURSOR` → cursor leakage from background apps**: Per MSDN, Windows does not send `WM_SETCURSOR` while mouse input is captured. WinForms' normal `Form.Cursor` application hooks `WM_SETCURSOR`, so under capture the cursor never gets re-applied after other apps call `SetCursor`. Symptom: during drag, cursor randomly shows hourglass (from a busy background window), up-down resize arrow (from something with a resize handle under the pointer), etc. Fix: set `Cursor.Current = _cursor` at the top of every `OnMouseMove` so the cursor is re-pinned per event.

**`Cursors.Cross` is a monochrome XOR cursor**: The built-in `IDC_CROSS` inverts the pixels underneath it for visibility, which renders cyan over red, white over neutral, etc. — it can look "wrong" when dragged across a colored crosshair or selection stroke. Solution: build a color cursor from an ARGB bitmap:
```csharp
using var bmp = new Bitmap(size, size, PixelFormat.Format32bppArgb);
using (var g = Graphics.FromImage(bmp)) { /* draw cross in solid colors */ }
var hIcon = bmp.GetHicon();
GetIconInfo(hIcon, out var info);
info.fIcon = false;
info.xHotspot = size / 2;
info.yHotspot = size / 2;
var hCursor = CreateIconIndirect(ref info);
DestroyIcon(hIcon);
if (info.hbmMask != IntPtr.Zero) DeleteObject(info.hbmMask);
if (info.hbmColor != IntPtr.Zero) DeleteObject(info.hbmColor);
return new Cursor(hCursor);
```
`Bitmap.GetHicon()` gives an icon with hotspot (0, 0); re-cooking via `GetIconInfo` + `CreateIconIndirect` with `fIcon=false` sets the proper cursor hotspot.

**`DrawLine` over complex update regions — ghost pixels at OLD strip intersections**: When you invalidate crosshair strips at both the old and new cursor positions and then `DrawLine` the full-width/full-height crosshair, the line gets clipped to the union of all invalidated strips — including the old ones. For a horizontal line at `Y = NEW_Y`, the clipping into the **old vertical strip at X = OLD_X** draws a 3-pixel horizontal segment at `(OLD_X, NEW_Y)`. The old vertical strip is then BitBlt'd clean the next frame, but a fresh ghost appears at the *new* OLD_X. Visually: a tiny cross chases the cursor down the row/column it just left. Fix: restrict the clip to just the **new** strips before `DrawLine`:
```csharp
var oldClip = e.Graphics.Clip;
using var newClip = new Region(newHorizontalStrip);
newClip.Union(newVerticalStrip);
e.Graphics.Clip = newClip;
e.Graphics.DrawLine(pen, ...);  // both lines
e.Graphics.Clip = oldClip;
oldClip.Dispose();
```

**Empirical: complex update regions smooth tracking** (mechanism unclear): A crosshair that invalidates just two thin monitor-spanning strips per cursor move can visibly "stutter" or "lag" during pre-drag tracking, even though paint completes in well under a vsync period. Adding a cursor-tracking invisible rectangle whose 4 edge-strips get invalidated on every move (even when nothing is actually drawn) smooths the motion noticeably. Best guess: the extra invalidations push the update region past a WinForms/GDI+/DWM complexity threshold where paint-pickup aligns more consistently with vsync. Don't try to derive this from first principles — just keep the invisible-rectangle trick handy for cursor-tracking overlays that feel jittery with sparse invalidations. `DwmFlush()` does **not** produce the same effect and comes with its own problems (see "`DwmFlush()` blocks the UI thread").

**`DwmFlush()` blocks the UI thread → cursor leakage**: Calling `DwmFlush()` after your paint to align frames to vsync blocks the thread for up to 16ms waiting for the compositor. During that block the message pump stalls, so `WM_SETCURSOR` and other queued messages pile up — and the cursor shape reverts to whatever a background window most recently set. Only use `DwmFlush` if you absolutely need vsync-aligned frame timing and have verified the pump-stall cost is acceptable for your UX.

**WPF `Window.Left/Top` initial placement uses primary-monitor DPI**: When you set `Window.Left/Top` in DIPs before `Show()`, WPF converts them to physical pixels using the primary monitor's DPI for the initial placement. On non-primary-DPI monitors this causes the window to land offset. Fix: after `Show()`, pin the window to the exact physical coordinates via `SetWindowPos`:
```csharp
var hwnd = new WindowInteropHelper(_dialog).Handle;
SetWindowPos(hwnd, IntPtr.Zero, physicalLeft, physicalTop, 0, 0,
             SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE);
```
This bypasses the WPF DIP pipeline entirely. Particularly relevant when one window places another relative to it (dialog anchored to a frame, popup anchored to a tray target, etc.) and the anchor lives on a non-primary-DPI monitor.

**Drawing text in a custom-painted overlay: GDI `TextRenderer`, not GDI+ `DrawString`**: Painting text with `Graphics.DrawString` onto an overlay (or any custom `OnPaint` / double-buffered surface) renders soft, poorly-hinted glyphs at fractional em sizes on a high-DPI monitor — it reads as blurry or "weirdly scaled." Switch to GDI `TextRenderer.DrawText`, the native ClearType path stock controls use → crisp glyphs. It also fixes vertical centering: GDI+ `StringFormat.LineAlignment = Center` (especially with `GenericTypographic`) centres the typographic line box, not the visual glyphs, so text sits low; `TextFormatFlags.VerticalCenter | SingleLine` (DT_VCENTER|DT_SINGLELINE) centres reliably. Measure and draw with the same font and matching flags:
```csharp
const TextFormatFlags Fmt  = TextFormatFlags.NoPadding | TextFormatFlags.SingleLine | TextFormatFlags.NoPrefix;
const TextFormatFlags Draw = Fmt | TextFormatFlags.VerticalCenter | TextFormatFlags.Left | TextFormatFlags.NoClipping;
Size sz = TextRenderer.MeasureText(g, text, font, new Size(int.MaxValue, int.MaxValue), Fmt);
TextRenderer.DrawText(g, text, font, rect, color, Draw);   // rect height = the box to centre in
```
- `NoPadding` kills GDI's few-px side padding (else tight layouts break); `NoClipping` stops an exact-width rect trimming the last glyph; use `HorizontalCenter` to centre in the rect instead of left-aligning. `TextRenderer` takes a `Color` (not a `Brush`), honors the Graphics clip region (via the HDC) but ignores its world transform (fine when there's none). Draw GDI+ shapes (FillPath, etc.) FIRST, then TextRenderer text — each `DrawText` flushes pending GDI+ ops when it checks out the HDC, so ordering holds.
- **Verification trap**: a downscaled screenshot (a 4K capture shrunk to fit) HIDES GDI+ text softness — the shrink looks fine but the user sees full-resolution mush. Judge text/render quality from a 1:1 crop.

## Achievement Icon Resolution

Steam/GBE achievement icons are 256x256 JPEG. Icon paths in `steam_settings/achievements.json` are relative to `steam_settings/` (e.g. `"icon": "img/abc123.jpg"`). Resolve with path traversal protection:

```csharp
var metaDirFull = Path.GetFullPath(metadataDir) + Path.DirectorySeparatorChar;
var exactPath = Path.GetFullPath(Path.Combine(metadataDir, iconName));
if (exactPath.StartsWith(metaDirFull, OrdinalIgnoreCase) && File.Exists(exactPath))
    return exactPath;
```

## High-DPI: PerMonitorV2 vs SystemAware

`Application.SetHighDpiMode(HighDpiMode.SystemAware)` locks the process to the DPI/scale that was active **at launch** — windows opened later (or dragged to a differently-scaled monitor) don't re-scale, and a Windows zoom change isn't picked up until the app restarts (even reopening a dialog reuses the stale scale). Use `HighDpiMode.PerMonitorV2` so each window adapts live, and override `Form.OnDpiChanged` to re-run any manual layout/fit (and not re-center on a DPI change, or the window jumps back to the original monitor mid-drag). DPI awareness is **process-wide**, so flipping it also changes the pixel/DIP math a WPF overlay uses to position itself — re-verify overlay placement after switching.

## Auto-sizing a fixed dialog to its content

`TableLayoutPanel.PreferredSize` is unreliable for a column of stacked AutoSize multi-line (wrapped) labels: it omits the last row and computes wrapped-label heights unwrapped, so the form ends up too short and clips text. To size a form to its content at any DPI:
1. Set each wrapping label's `MaximumSize = new Size(wrapWidth, 0)` so it wraps.
2. Call `PerformLayout()`.
3. Read the panel's realized `Height` (not `PreferredSize`) and set `ClientSize` from it.

For custom rows (e.g. an icon + label checklist), derive the row height from `Font.Height` (DPI-correct) rather than a hard-coded pixel value, or descenders clip at higher scaling. Keep an `AutoScroll` panel as a fallback so content taller than the screen stays reachable instead of being cut off.

## A form built in code needs suspended layout, or DPI scaling skips its controls

A form written by hand rather than by the designer sets `AutoScaleDimensions = new SizeF(96F, 96F)` and `AutoScaleMode = AutoScaleMode.Dpi`, then adds its controls. Without `SuspendLayout()` first, the scaling pass runs while the form is still empty: afterwards `AutoScaleDimensions` already reads the monitor's DPI (144 at 150%), and every control added later keeps its 96-DPI pixel sizes while its font is 150%. The symptom is text that wraps early and boxes that look narrow for their font. Do what designer code does: `SuspendLayout()` before setting the scale properties, add every control, then `ResumeLayout(false); PerformLayout();`. Found 2026-09-24 in url-cleaner's confirm window, whose form width went from 476 px to 672 px at 150% with that one change.

**Checking a form's layout without putting it on screen:** a throwaway console project (`net10.0-windows`, `UseWindowsForms`, `ApplicationHighDpiMode` set like the app's) can reference the app's exe project, construct the form, show it without activating it as "A hidden form lays out differently from a shown one" describes (a plain `Show()` activates the probe and takes focus from whatever the user is typing in), and save `form.DrawToBitmap(...)` to a PNG. Printing `DeviceDpi`, `AutoScaleDimensions` and `CurrentAutoScaleDimensions` before and after `Show()` is what exposed the hidden-form trap. The title bar renders inactive, which is an artifact of the method.

**A hidden form lays out differently from a shown one.** A form whose handle exists but which was never shown measured correctly while the shown dialog was broken: there, a control set `Visible = false` still kept its table row, so the `TableLayoutPanel` row-skipping trap never fired. Why is unmeasured; the visibility of a never-shown form's children is the likely difference. To reproduce a real layout without taking the screen or focus, make the window visible without activating it: `Opacity = 0`, `ShowInTaskbar = false`, `ShowWindow(form.Handle, 4 /* SW_SHOWNOACTIVATE */)`, `Application.DoEvents()`, then move it to `(-5000, -5000)`. This is the show step for every layout probe in this file. From an xUnit test, this runs on a thread set to `ApartmentState.STA`, with private fields and methods reached by reflection. Delete the probe afterwards. Measured 2026-11-10 in achievement-overlay's Add game dialog.

## Two layout panel traps that only show with a control hidden or a column auto-sized

- **`TableLayoutPanel` places unpositioned controls by skipping hidden ones.** Controls added with `Controls.Add(c)` and no cell take the next free cell at layout time, and an invisible control takes none. So hiding one control moves every control after it up one row, and each lands in the `RowStyle` meant for its predecessor. In the Add game dialog a `Percent 100` last row was left empty while the log it was meant for sat in an `AutoSize` row one line tall. Pin each control with `SetCellPosition(control, new TableLayoutPanelCellPosition(col, row))` whenever the row styles differ and any control can be hidden.
- **A `FlowLayoutPanel` in an `AutoSize` table column wraps to one control per line.** The table asks it for its preferred size under a narrow constraint, and with the default `WrapContents = true` it answers with its buttons stacked. Its row is then sized to one line, so every button after the first is clipped out of sight. Set `WrapContents = false` on a button bar.

## Tray balloons on Windows 11

`NotifyIcon.ShowBalloonTip` still works on Windows 11, which shows the balloon as a toast, but it behaves differently from the documentation. All of this was observed 2026-09-24:

- **Balloons queue.** A second balloon sent 0.7 s after the first appeared only once the first had gone, 3 to 5 seconds later. The documentation says a new balloon replaces the one showing. Combine what one event raises into a single balloon, or the later ones arrive stale.
- **Under Do Not Disturb they vanish.** No banner is shown, and Windows 11 doesn't keep balloons in the notification center at all, so they are gone without a trace. `ShowBalloonTip` gives no sign of it.
- **`SHQueryUserNotificationState` doesn't see Do Not Disturb.** It returned `QUNS_ACCEPTS_NOTIFICATIONS` while Do Not Disturb was on. The WinRT `ToastNotificationManager.GetDefault().NotificationMode` does: `PriorityOnly` under Do Not Disturb, `Unrestricted` otherwise. From PowerShell 5.1: `$null = [Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime]; [Windows.UI.Notifications.ToastNotificationManager]::GetDefault().NotificationMode`.
- **Windows' notification database is no evidence either way.** Balloons don't appear in `%LOCALAPPDATA%\Microsoft\Windows\Notifications\wpndatabase.db`, whether they were shown or not.
- **Log every balloon's text.** Under Do Not Disturb the log is the only record of what the user was told.
- **Empty text throws.** `ShowBalloonTip` throws `ArgumentException` on empty or null text; an empty title is accepted. Validate the text before calling.

## A tray app's window and the foreground

A tray app is a background process, so Windows usually refuses it the foreground. Observed 2026-09-24 with a confirm window opened in response to `WM_CLIPBOARDUPDATE`:

- **The first window after a copy in the browser came to the front and took the keyboard.**
- **A later `Activate()` on the same window was refused**, when a re-copy brought it forward: `GetForegroundWindow()` wasn't the form, `FlashWindowEx` flashed the taskbar button, and typing stayed in the browser.
- **Clicking one of the app's balloons first doesn't help.** The next `Activate()` was refused just the same.
- **A `TopMost` window stays above the browser** when the browser is clicked, so it never ends up hidden behind it.

## WinForms menus under a WPF ShowDialog loop never close

A tray app that opens its WPF windows with `ShowDialog` hands the thread to WPF's dispatcher loop for as long as one is open. WinForms closes a `ContextMenuStrip` from a message filter that only its own loop runs, so while the WPF dialog is up, every WinForms menu stays open on an outside click: the `NotifyIcon`'s tray menu, and any `ContextMenuStrip` the WPF window shows itself. Clicking an item still closes it, which hides the bug in a one-item menu.

The documented fix is one call at startup, before any dialog: `System.Windows.Forms.Integration.WindowsFormsHost.EnableWindowsFormsInterop()`. It hooks `ComponentDispatcher.ThreadFilterMessage` so WinForms' filters see the WPF loop's messages ("Windows Forms and WPF Interoperability Input Architecture" on learn.microsoft.com). Applied 2026-11-10 in a tray app after the tray menu stuck open over a modal WPF window; the user did not report it again, which is not the same as a confirmed close.

Hand-closing the menu from the WPF window (`PreviewMouseDown`, `Deactivated`, Esc) covers only clicks inside that window and misses the tray menu entirely; the interop call covers both.

Showing a WinForms `ContextMenuStrip` from WPF is how to make a window's menus match the tray's look, since a WPF `ContextMenu` takes the Fluent theme's. Position it with `element.PointToScreen(...)`, which returns physical pixels, as `Show(System.Drawing.Point)` expects. To keep a checklist menu open across clicks, cancel `Closing` when `CloseReason == ItemClicked`. Dispose it from `Closed` through `Dispatcher.BeginInvoke`, so a click handler it raised has finished first.

## SharpCompress: extracting a solid .7z

For a **solid** `.7z` (e.g. GBE's `emu-win-release.7z`), iterating `archive.Entries` and calling `entry.WriteToDirectory(...)` per entry re-decompresses from the block start each time — O(n²), pathologically slow. Use the sequential reader instead:

```csharp
using var archive = SevenZipArchive.OpenArchive(new FileInfo(path), new ReaderOptions());
long total = archive.TotalUncompressedSize, done = 0;
using var reader = archive.ExtractAllEntries();
while (reader.MoveToNextEntry()) {
    ct.ThrowIfCancellationRequested();
    if (reader.Entry.IsDirectory) continue;
    using var src = reader.OpenEntryStream();
    using var dst = File.Create(outPath);
    // manual copy loop: report done/total as %, and ThrowIfCancellationRequested() mid-file
}
```

Streaming each entry yourself (rather than `reader.WriteEntryToDirectory`) lets you report byte-level progress and cancel mid-file — extraction is synchronous and otherwise can't be cancelled until it finishes. Always consume each non-directory entry's stream (write to `Stream.Null` if skipping) so the reader stays in sync on a solid archive.

## Read-only text panes, and other WPF/WinForms traps from a diagnostics window

A window whose job is "show the user a document and let them read it" is not a form, and the default
controls fight that. Everything here was measured on Windows 11, .NET 10, `ThemeMode="System"`.

### A `TextBox` inside a `ScrollViewer` never scrolls

The `ScrollViewer` measures its child with unbounded height, so the `TextBox` sizes itself to the
whole document and its own scrollbars never appear. Put the pane in a plain `Grid` row sized `*`,
with the chrome rows `Auto`, and let the `TextBox` scroll itself. This is why a settings-style
page-in-a-ScrollViewer layout cannot simply be reused for a text pane.

### `Cursor` is an inherited property, so the I-beam leaks onto the scrollbar

`TextBox` sets `Cursor = IBeam` on the control, and the `ScrollBar` inside its own template inherits
it. Every other Windows app shows the **arrow** over a scrollbar (never a hand — a hand means link),
so the pane looks subtly wrong and nobody can say why. Fix inside the TextBox's resources:

```xml
<TextBox.Resources>
  <Style TargetType="ScrollBar"><Setter Property="Cursor" Value="Arrow" /></Style>
</TextBox.Resources>
```

Verify with `GetCursorInfo` + `LoadCursor(NULL, IDC_ARROW/IDC_HAND/IDC_IBEAM)` and compare handles —
it is a two-minute measurement and beats arguing about what the cursor "should" be.

### The Fluent focus underline says nothing on a read-only pane

The Fluent `TextBox` draws an accent underline when focused. On something read-only that reads as an
edit box waiting for typing. Rather than hunting the theme's focus-brush resource key, give the pane
a template with no input chrome at all — selection and scrolling survive, everything else goes:

```xml
<TextBox.Template>
  <ControlTemplate TargetType="TextBox">
    <ScrollViewer x:Name="PART_ContentHost" Focusable="False"
                  HorizontalScrollBarVisibility="{TemplateBinding ScrollViewer.HorizontalScrollBarVisibility}"
                  VerticalScrollBarVisibility="{TemplateBinding ScrollViewer.VerticalScrollBarVisibility}" />
  </ControlTemplate>
</TextBox.Template>
```

`PART_ContentHost` is the only part a `TextBox` template strictly needs. Put the border on a wrapper
so the card supplies the chrome.

### Fluent scrollbar metrics, and when horizontal scrolling is the wrong answer

Measured at 144 DPI (1.5x): native `SM_CYHSCROLL` is **26 px**, the Fluent *horizontal* scrollbar
reserves **18 px** (12 DIP) and paints **4 px** at rest, 10 px hovered. The *vertical* one matches
native at 26 px. So a horizontal scrollbar is a 4-physical-pixel hit target at rest.

Before restyling it, ask whether the pane should scroll sideways at all. For content whose long lines
are the point (file paths, log lines), `TextWrapping="Wrap"` plus
`HorizontalScrollBarVisibility="Disabled"` is better than any scrollbar: horizontal scrolling hides
the ends of exactly the lines the user opened the window to read.

### WinForms: a `CheckBox` with `Text` makes its label part of the checkbox

`new CheckBox { Text = "Log" }` means clicking the word "Log" toggles it. In any layout where that
word doubles as a section header, reaching for the header silently changes the setting. Give the
checkbox `Text = ""` and put the caption in its own `Label`.

### WinForms `TabControl` has almost no selected state on Windows 11

The stock rendering gives the selected tab so little contrast that the strip reads as a row of plain
words. Owner-drawing it (`TabDrawMode.OwnerDrawFixed` + a `DrawItem` handler) is possible but is
hand-painting with `SystemColors` guesses. A templated nav rail (`ListBox` + a `ListBoxItem`
`ControlTemplate` carrying row fill, an accent marker and SemiBold) gives three simultaneous signals
instead of one washed-out one, holds longer captions, and is reusable across dialogs.

### A `ListBoxItem` whose content is a panel has no accessible name

`AutomationProperties.SetName(row, "Log")` is needed, or a screen reader (and any UI Automation
script) reads `System.Windows.Controls.ListBoxItem`. Keep it in sync when the row's state changes:
`"Log, left out"`. Related: a templated `ToggleButton` reports to UI Automation as **Button** with a
`TogglePattern`, not as a `CheckBox` — a script looking for `ControlType.CheckBox` finds nothing.

### `UseWindowsForms` + `ImplicitUsings` puts `System.Windows.Forms` in global scope

In a project with both `UseWPF` and `UseWindowsForms`, `MessageBox`, `Clipboard`, `Application` and
friends are ambiguous in WPF files. Qualify: `System.Windows.MessageBox.Show(...)`. Note
`System.Windows.Forms.Clipboard.SetText` retries internally where the WPF one throws
`CLIPBRD_E_CANT_OPEN` when another process holds the clipboard — in a mixed app, deliberately using
the WinForms one (with a comment saying why) is the more robust choice.

It also **takes two away**. The desktop SDK swaps the implicit-using set rather than extending it, so
`System.IO` and `System.Net.Http` — both present under a plain `Microsoft.NET.Sdk` — are gone, and
`Path`, `File` and `IOException` fail with `CS0103: The name 'Path' does not exist in the current
context`. The error names types everyone assumes are always in scope, so it reads as a broken
reference rather than a missing using. Read the generated list rather than guessing at it:

```
$ cat obj/Debug/net10.0-windows/<Assembly>.GlobalUsings.g.cs
global using System;
global using System.Collections.Generic;
global using System.Drawing;
global using System.Linq;
global using System.Threading;
global using System.Threading.Tasks;
global using System.Windows.Forms;
```

Every file touching the filesystem therefore carries an explicit `using System.IO;`. This bites a
*new* project added to such a solution hardest — a console tool referencing the app, say — because
the existing files already have the using and look like they never needed one.

### Sharing chrome between two WPF dialogs

Once a second window wants the same look, move the styles to a `ResourceDictionary` (build action
`Page`, referenced by `pack://application:,,,/<Assembly>;component/DialogStyles.xaml`) and the
runtime brushes to a static helper taking the window's `ResourceDictionary`. Brushes written into a
window's own `Resources` still win `DynamicResource` lookups over the merged dictionary, so the split
works. Verify **both** windows in light and dark after the move — the extraction silently touches the
already-shipped one.
