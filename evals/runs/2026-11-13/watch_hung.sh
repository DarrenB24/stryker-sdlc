#!/bin/bash
# One line per claude agent under the worker that has run 30+ minutes on under 30 s of CPU (likely hung).
W=$(grep '^worker' /Users/simrankheterpal/Documents/mdp/Fall2026/runs/2026-11-13/procs2.txt | tail -1 | awk '{print $2}')
seen=""
while true; do
  for p in $(pgrep -P "$W" claude; pgrep -f "claude -p" | while read q; do ps -o ppid= -p $q | grep -q " *$W$" && echo $q; done | sort -u); do
    read et cpu <<< "$(ps -o etime=,time= -p $p 2>/dev/null)"
    [ -z "$et" ] && continue
    secs=$(echo "$et" | awk -F'[-:]' '{n=NF; s=$n+$(n-1)*60; if(n>=3)s+=$(n-2)*3600; if(n>=4)s+=$(n-3)*86400; print s}')
    c=$(echo "$cpu" | awk -F'[:.]' '{print $1*60+$2}')
    if [ "$secs" -gt 1800 ] && [ "$c" -lt 30 ]; then
      case "$seen" in *" $p "*) ;; *) echo "HUNG agent pid $p running $et with cpu $cpu"; seen="$seen $p ";; esac
    fi
  done
  sleep 60
done
