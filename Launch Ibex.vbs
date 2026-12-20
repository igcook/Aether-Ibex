' 1-Click Silent Windows Launcher for IBEX // AETHER RK-2038
' Launches with zero Command Prompt / PowerShell popups.
' Priority:
'   1. dist\IbexPlanner\IbexPlanner.exe (standalone PyInstaller build)
'   2. .venv\Scripts\pythonw.exe IbexPlanner.pyw
'   3. venv\Scripts\pythonw.exe IbexPlanner.pyw
'   4. System pythonw.exe IbexPlanner.pyw

Option Explicit

Dim fso, shell, baseDir, exePath, venvPyw, venvPyw2, pywScript
Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")

baseDir = fso.GetParentFolderName(WScript.ScriptFullName)
shell.CurrentDirectory = baseDir

exePath = baseDir & "\dist\IbexPlanner\IbexPlanner.exe"
venvPyw = baseDir & "\.venv\Scripts\pythonw.exe"
venvPyw2 = baseDir & "\venv\Scripts\pythonw.exe"
pywScript = baseDir & "\IbexPlanner.pyw"

If fso.FileExists(exePath) Then
    shell.Run """" & exePath & """", 0, False
ElseIf fso.FileExists(venvPyw) Then
    shell.Run """" & venvPyw & """ """ & pywScript & """", 0, False
ElseIf fso.FileExists(venvPyw2) Then
    shell.Run """" & venvPyw2 & """ """ & pywScript & """", 0, False
Else
    shell.Run "pythonw.exe """ & pywScript & """", 0, False
End If
