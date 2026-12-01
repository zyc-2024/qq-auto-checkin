Option Explicit
' Start only main.py (hidden). Does NOT touch NapCat or Task Scheduler.

Dim fso, sh, root, pythonw
Set fso = CreateObject("Scripting.FileSystemObject")
Set sh = CreateObject("WScript.Shell")
root = fso.GetParentFolderName(fso.GetParentFolderName(WScript.ScriptFullName))
sh.CurrentDirectory = root

pythonw = "pythonw.exe"
If fso.FileExists(root & "\scripts\pythonw.txt") Then
    Dim text
    text = fso.OpenTextFile(root & "\scripts\pythonw.txt", 1).ReadAll
    text = Replace(text, vbCr, "")
    text = Replace(text, vbLf, "")
    If Trim(text) <> "" Then pythonw = Trim(text)
End If

sh.Run """" & pythonw & """ """ & root & "\main.py""", 0, False
