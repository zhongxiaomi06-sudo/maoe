#!/bin/zsh -f
cd -- "$0:A:h" || exit 1
umask 077
exec /usr/bin/env -i PATH=/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin HOME="$HOME" /usr/bin/python3 -IB tools/choose_projects.py "$@"
