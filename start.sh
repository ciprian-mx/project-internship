#!/bin/sh
# Opens the app on macOS and Linux: sh start.sh
cd "$(dirname "$0")" || exit 1
for py in python3 python; do
  if $py -c "import sys; sys.exit(sys.version_info < (3, 8))" >/dev/null 2>&1; then
    exec $py -m app "$@"
  fi
done
echo "Python 3.8 or newer was not found. Install it from https://www.python.org/downloads/"
exit 1
