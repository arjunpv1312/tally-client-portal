Option Explicit

Dim shell
Dim files
Dim scriptDirectory

Set shell = CreateObject("WScript.Shell")
Set files = CreateObject("Scripting.FileSystemObject")
scriptDirectory = files.GetParentFolderName(WScript.ScriptFullName)

shell.CurrentDirectory = scriptDirectory
shell.Run "cmd.exe /c run_sync.bat --silent", 0, False
