Set fso = CreateObject("Scripting.FileSystemObject")
Set sh = CreateObject("WScript.Shell")
projDir = fso.GetParentFolderName(WScript.ScriptFullName)
pyw = projDir & "\.venv\Scripts\pythonw.exe"
If Not fso.FileExists(pyw) Then
    pyw = projDir & "\.venv\Scripts\python.exe"
End If
sh.CurrentDirectory = projDir
sh.Run """" & pyw & """ -m aurora_eves --settings", 0, False
