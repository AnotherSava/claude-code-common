# Showing a Windows notification from a background script

A script with no window, such as a scheduled task under `pythonw`, has no other way to tell the user something at
once. Windows 11 shows a toast from an unpackaged script when the notifier is created under an application id Windows
already knows, and Windows PowerShell has one. The toast is then attributed to Windows PowerShell. Measured
2026-12-31, unelevated:

```powershell
$null = [Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime]
$template = [Windows.UI.Notifications.ToastTemplateType]::ToastText02
$xml = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent($template)
$lines = $xml.GetElementsByTagName('text')
$null = $lines.Item(0).AppendChild($xml.CreateTextNode($env:TOAST_TITLE))
$null = $lines.Item(1).AppendChild($xml.CreateTextNode($env:TOAST_BODY))
$id = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe'
$toast = New-Object Windows.UI.Notifications.ToastNotification $xml
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($id).Show($toast)
```

- **Run it in Windows PowerShell 5.1** (`powershell.exe`). The first line loads a WinRT type by a syntax PowerShell 7
  does not have.
- **Pass the text through environment variables**, as here, so a quote or an error message in it needs no escaping.
- **Start it with `CREATE_NO_WINDOW`** from a `pythonw` parent, or a console window flashes.
- **Read back what Windows accepted** with `[Windows.UI.Notifications.ToastNotificationManager]::History.GetHistory($id)`,
  and remove test toasts with `History.Clear($id)`, which clears every toast under that id. Being in the history does
  not show that a banner appeared; the notifier's `Setting` and the manager's `GetDefault().NotificationMode` say
  whether one is allowed.
- **Log every notification's text as well.** Nothing reports back that the user saw it.

Tray balloons (`NotifyIcon.ShowBalloonTip`) behave differently: `dotnet-tray-app.md`.
