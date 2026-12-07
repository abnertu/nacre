# Show a declared file and service, then build and deploy them. Run it through record.py,
# which supplies the output and the session that the hidden line enters.

Set Shell bash
Set FontSize 18
Set Width 1200
Set Height 600
Set Padding 24
Set Theme "TokyoNight"
Set TypingSpeed 60ms
Set WaitPattern /^\$\s*$/
Set WaitTimeout 30m

Hide
Type 'source "$NACRE_DEMO_ENTER"'
Enter
Wait
Type "clear"
Enter
Wait
Show

Type "cat demo.nix"
Enter
Wait
Sleep 2500ms

Type "nacre status"
Enter
Wait
Sleep 1500ms

Type "nacre build"
Enter
Sleep 500ms
Wait
Sleep 2s

Type "nacre plan"
Enter
Sleep 500ms
Wait
Sleep 4s

Type "nacre switch"
Enter
Sleep 500ms
Wait
Sleep 1500ms

Type "nacre plan"
Enter
Sleep 500ms
Wait
Sleep 3s

Type "cat /etc/nacre-demo"
Enter
Wait
Sleep 1s

Type "systemctl is-active nacre-demo.service"
Enter
Wait
Sleep 3s
