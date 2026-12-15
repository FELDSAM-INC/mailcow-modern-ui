#!/bin/sh
# Chooses where the Modern UI opens: at / or at /ng/. Run it on the mailcow host, as
# /opt/mailcow-modern-ui/switch.sh or as switch-modern-ui.sh in the mailcow directory.
set -eu

usage() {
    cat <<'EOF'
Choose where the mailcow Modern UI opens.

  switch.sh [--mailcow-dir PATH] [/ | /ng/]
  Without a path it shows the current choice and asks before changing to the other one.
    /      the Modern UI opens at /; mailcow's classic interface stays at /index.php
    /ng/   the Modern UI opens at /ng/; mailcow's classic interface stays at /
  nginx is tested and reloaded; a failed change restores the previous routes.
  The mailcow directory is --mailcow-dir, MAILCOW_DIR, the directory this command is
  linked into, the current directory, or the one saved by install.sh.
EOF
}

fail() {
    printf '%s\n' "$1" >&2
    exit 1
}

# BEGIN shared by update.sh and switch.sh
# The directory of the real script: the commands are also linked into the mailcow directory.
real_directory() {
    target=$1
    while [ -L "$target" ]; do
        link=$(readlink "$target")
        case $link in
            /*) target=$link ;;
            *) target=$(dirname -- "$target")/$link ;;
        esac
    done
    CDPATH='' cd -- "$(dirname -- "$target")" && pwd
}

# The mailcow directory: --mailcow-dir, MAILCOW_DIR, the directory this command is linked
# into, the current directory, or the one install.sh saved. Printed as an absolute path.
mailcow_directory() {
    invoked=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
    if [ -n "$mailcow_dir" ]; then
        chosen=$mailcow_dir
    elif [ -n "${MAILCOW_DIR:-}" ]; then
        chosen=$MAILCOW_DIR
    elif [ "$invoked" != "$tools_dir" ] && [ -f "$invoked/mailcow.conf" ]; then
        chosen=$invoked
    elif [ -f ./mailcow.conf ]; then
        chosen=.
    elif [ -s "$tools_dir/.mailcow-dir" ]; then
        chosen=$(head -n 1 "$tools_dir/.mailcow-dir")
    else
        fail 'The mailcow directory is not known. Pass --mailcow-dir PATH, or run this command from the mailcow directory.'
    fi
    [ -d "$chosen" ] || fail "The mailcow directory does not exist: $chosen"
    CDPATH='' cd -- "$chosen" && pwd
}
# END shared by update.sh and switch.sh

main() {
    tools_dir=$(real_directory "$0")
    mailcow_dir=
    wanted=
    while [ "$#" -gt 0 ]; do
        case $1 in
            --help|-h)
                usage
                return 0
                ;;
            --mailcow-dir)
                if [ "$#" -lt 2 ] || [ -z "$2" ]; then
                    echo 'Supply a directory after --mailcow-dir.' >&2
                    exit 2
                fi
                mailcow_dir=$2
                shift
                ;;
            --mailcow-dir=*) mailcow_dir=${1#--mailcow-dir=} ;;
            /|/ng/) wanted=$1 ;;
            /ng) wanted=/ng/ ;;
            *)
                echo "Unknown argument: $1. The path is / or /ng/." >&2
                exit 2
                ;;
        esac
        shift
    done
    root=$(mailcow_directory)

    current=$(python3 "$tools_dir/scripts/manage.py" ui-path --mailcow-dir "$root")
    if [ "$current" = inactive ]; then
        fail 'The Modern UI is not installed or its routes are not active in this mailcow directory.'
    fi
    if [ -z "$wanted" ]; then
        if [ "$current" = / ]; then
            wanted=/ng/
        else
            wanted=/
        fi
        echo "The Modern UI opens at $current now."
        if [ ! -t 0 ]; then
            fail "Run this command from a terminal, or name the path: $0 $wanted"
        fi
        printf 'Change it to %s? [y/N] ' "$wanted"
        IFS= read -r answer || answer=
        case $answer in
            y|Y|yes|YES|Yes) ;;
            *)
                echo 'Nothing was changed.'
                return 0
                ;;
        esac
    elif [ "$wanted" = "$current" ]; then
        echo "The Modern UI already opens at $current."
        return 0
    fi

    python3 "$tools_dir/scripts/manage.py" activate --mailcow-dir "$root" --ui-path "$wanted" >/dev/null
    if [ "$wanted" = / ]; then
        echo 'The Modern UI now opens at /. The classic interface stays at /index.php.'
    else
        echo 'The Modern UI now opens at /ng/. The classic interface is back at /.'
    fi
}

main "$@"
