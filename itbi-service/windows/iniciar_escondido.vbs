' Abre o robo do ITBI SEM a janela preta (ela fica escondida).
' Para parar o robo: parar_robo.bat
Set fso = CreateObject("Scripting.FileSystemObject")
pasta = fso.GetParentFolderName(WScript.ScriptFullName)
CreateObject("WScript.Shell").Run """" & pasta & "\iniciar.bat""", 0, False
