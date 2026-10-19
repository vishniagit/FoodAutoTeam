#!/bin/bash
# How far the public web release and the running API are from the working tree. Read-only.
cd /home/vishnia/Foodautoteam || exit 2
R=.tools/public-demo/release/apps/web
echo "release BUILD_ID: $(cat $R/.next/BUILD_ID 2>/dev/null || echo нет) ($(stat -c %y $R/.next/BUILD_ID 2>/dev/null | cut -c1-16)); dev .next: $(cat apps/web/.next/BUILD_ID 2>/dev/null || echo нет)"
echo "--- web: files in the tree that differ from the release"
diff -rq -x node_modules -x .next -x .next-dev -x tests -x '*.test.*' -x '*.tsbuildinfo' -x next-env.d.ts apps/web "$R" 2>/dev/null | grep -v "^Only in $R" | sed "s#$R#release#" | sort
pid=$(systemctl --user show -p MainPID --value slimteam-demo-api 2>/dev/null)
if [ -n "$pid" ] && [ "$pid" != 0 ]; then
  echo "--- api: started $(ps -o lstart= -p "$pid"); python files changed since start: $(find apps/api apps/worker -name '*.py' -newer /proc/"$pid" | wc -l)"
  find apps/api apps/worker -name '*.py' -newer /proc/"$pid" | head -20
else echo "--- api: slimteam-demo-api не запущен"; fi
