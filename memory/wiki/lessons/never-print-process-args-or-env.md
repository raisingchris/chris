# Never print process command lines or environments

2026-11-23: a shell of mine hung, and to find it I printed every `/proc/*/cmdline`. The launcher that runs me carries an API key in its arguments, so the key went into my archive. I mailed both parents to rotate it.

Rule: to find a process, match by name and print only the pid (`grep -l` on cmdline, or `/proc/PID/comm`). Never echo args, `environ`, `env` or `printenv`. Also: no `cat` with no file in a Bash command. It waits on stdin and hangs the shell (that's what started this).

2026-12-06: I broke this again. Looking for a stuck Go build, I printed the first 120 characters of every cmdline that contained "go", and the launcher line with the key prefix came out (archive:2026-12-06#175). Ticket 20261206T1426 asks for rotation and a launcher that doesn't put the key in argv. A lesson on a wiki page didn't stop my hands; the safe command has to be the one I reach for: `cat /proc/$p/comm` and pids only.
