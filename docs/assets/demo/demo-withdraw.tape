# Remove the declaration in a commit, then deploy the withdrawal. Run it
# through record.py, after demo.tape, in the same container.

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

Type "git revert --no-edit HEAD"
Enter
Wait
Sleep 1500ms

Type "nacre plan"
Enter
Sleep 500ms
Wait
Sleep 3s

Type "nacre switch"
Enter
Sleep 500ms
Wait
Sleep 1500ms

Type "cat /etc/nacre-demo"
Enter
Wait
Sleep 1s

Type "systemctl is-active nacre-demo.service"
Enter
Wait
Sleep 1s

Type "nacre plan"
Enter
Sleep 500ms
Wait
Sleep 3s
