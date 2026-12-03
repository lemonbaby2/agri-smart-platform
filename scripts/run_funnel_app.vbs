' Silent launcher for the Agri platform cloud service (Tailscale Funnel target).
' Path is ASCII-only via the C:\agri junction, so no codepage issues.
Set sh = CreateObject("WScript.Shell")
sh.Run """C:\agri\scripts\run_funnel_app.bat""", 0, False
