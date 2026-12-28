# The README's quick start: the test passes, a bug is planted in the notebook, and the
# test catches it. Run with `vhs quickstart.tape` from a folder that holds the quick
# start's four files and a .venv with lakepreflight[spark] installed from PyPI.
Output quickstart.gif

Set Shell "bash"
Set FontSize 18
Set Width 1200
Set Height 560
Set Padding 24
Set TypingSpeed 35ms
Set Framerate 24
Set WindowBar Colorful

# Not shown: turn on the environment and use a plain prompt, so no user or computer
# name appears.
Hide
Type "source .venv/bin/activate && export PS1='$ ' JAVA_HOME=$(/usr/libexec/java_home -v 17) && clear"
Enter
Sleep 500ms
Show

Type "pytest -q --show-capture=no"
Enter
Wait+Screen@60s /passed in/
Sleep 2s

Type "# Plant a bug: sum only price instead of qty * price"
Enter
Type "sed -i '' 's/SUM(qty [*] price)/SUM(price)/' notebooks/daily_sales.py"
Enter
Sleep 500ms
Type "grep SUM notebooks/daily_sales.py"
Enter
Sleep 1.5s

Type "pytest -q --show-capture=no --tb=short"
Enter
Wait+Screen@60s /failed in/
Sleep 5s
