Option Explicit

Dim shell
Dim command
Dim cmdPath
Dim exitCode

If WScript.Arguments.Count < 1 Then
    WScript.Quit 1
End If

cmdPath = WScript.Arguments(0)
command = "cmd.exe /c """ & cmdPath & """"
Set shell = CreateObject("WScript.Shell")
exitCode = shell.Run(command, 0, True)
WScript.Quit exitCode
