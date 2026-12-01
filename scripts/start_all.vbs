Option Explicit
' Start NapCat (hidden) and the check-in scheduler on Windows logon.
' Registered by scripts\setup_autostart.ps1.

Dim fso, sh, root, napcatUp, xhr, pythonw, exec

Set fso = CreateObject("Scripting.FileSystemObject")
Set sh = CreateObject("WScript.Shell")
root = fso.GetParentFolderName(fso.GetParentFolderName(WScript.ScriptFullName))
sh.CurrentDirectory = root

' 1) Skip NapCat start if the OneBot HTTP port already responds.
napcatUp = False
On Error Resume Next
Set xhr = CreateObject("MSXML2.ServerXMLHTTP.6.0")
xhr.setTimeouts 800, 800, 800, 800
xhr.open "GET", "http://127.0.0.1:3000/", False
xhr.send
If Err.Number = 0 Then napcatUp = True
Err.Clear
On Error GoTo 0
Set xhr = Nothing

If Not napcatUp Then
    sh.Run """" & root & "\scripts\run_napcat.bat""", 0, False
End If

' 2) Start the scheduler hidden.
pythonw = "pythonw.exe"
If fso.FileExists(root & "\scripts\pythonw.txt") Then
    Dim s
    s = fso.OpenTextFile(root & "\scripts\pythonw.txt", 1).ReadAll
    s = Replace(s, vbCr, "")
    s = Replace(s, vbLf, "")
    pythonw = Trim(s)
End If
If pythonw = "" Then pythonw = "pythonw.exe"

sh.Run """" & pythonw & """ """ & root & "\main.py""", 0, False
