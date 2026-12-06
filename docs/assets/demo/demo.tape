# The README terminal demo. Run it through record.py, which supplies the
# outputs and the hidden setup that redacts each `nacre` command.

Set Shell bash
Set FontSize 22
Set Width 1400
Set Height 460
Set Padding 28
Set Theme "nord"
Set TypingSpeed 70ms
Set WaitPattern /^\$\s*$/
Set WaitTimeout 10m

Hide
Type 'source "$NACRE_DEMO_SETUP" && clear'
Enter
Wait
Show

Type "nacre --version"
Sleep 400ms
Enter
Wait
Sleep 2s

Type "nacre status"
Sleep 400ms
Enter
Wait
Sleep 6s

Hide
Type "clear"
Enter
Wait
Show

Type "nacre build"
Sleep 400ms
Enter
Wait
Sleep 5s
