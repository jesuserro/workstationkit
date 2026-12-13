Option Explicit

Dim shell, files, folder, command
Set shell = CreateObject("WScript.Shell")
Set files = CreateObject("Scripting.FileSystemObject")
folder = files.GetParentFolderName(WScript.ScriptFullName)
command = "powershell.exe -NoProfile -NonInteractive -File """ & folder & "\Herdr-LocalCI-Notifier.ps1""" & _
          " -ConfigPath """ & folder & "\notifier.json"""
WScript.Quit shell.Run(command, 0, True)
