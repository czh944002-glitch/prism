Set fso = CreateObject("Scripting.FileSystemObject")
Set sh = CreateObject("WScript.Shell")
dir = fso.GetParentFolderName(WScript.ScriptFullName)
sh.CurrentDirectory = dir
venvPyw = fso.BuildPath(fso.GetParentFolderName(dir), "prism-venv\Scripts\pythonw.exe")
If fso.FileExists(venvPyw) Then
  pyw = """" & venvPyw & """"
Else
  pyw = "pythonw.exe"
End If
sh.Run pyw & " -B """ & dir & "\app.py""", 0, False
