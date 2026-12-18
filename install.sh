#!/bin/sh
# Installs mailcow Modern UI on an existing, running mailcow server. Run it as root.
# It downloads the tools of its release, asks where mailcow is and where the new interface
# should open, then installs and starts everything. Running it again is safe.
set -eu

RELEASE=v1.1.1
REPOSITORY=${MODERN_UI_REPOSITORY:-https://github.com/FELDSAM-INC/mailcow-modern-ui.git}

usage() {
    cat <<EOF
Install mailcow Modern UI $RELEASE on an existing mailcow server.

  install.sh [--mailcow-dir PATH] [--ui-path /ng/|/] [--tools-dir PATH] [--yes]
    --mailcow-dir PATH   the mailcow directory; asked for when omitted
    --ui-path /ng/       keep mailcow's classic interface at / (asked for when omitted)
    --ui-path /          open the Modern UI at /; the classic interface stays at /index.php
    --tools-dir PATH     where the tools are kept (default: /opt/mailcow-modern-ui)
    --yes                ask nothing: use the options given and the defaults
EOF
}

fail() {
    printf '%s\n' "$1" >&2
    exit 1
}

# Asks a question on the terminal and prints the answer, or the default for an empty one.
ask() {
    if [ "$assume_yes" = 1 ]; then
        printf '%s\n' "$2"
        return 0
    fi
    printf '%s' "$1" >&2
    IFS= read -r answer || answer=
    printf '%s\n' "${answer:-$2}"
}

is_mailcow() {
    [ -f "$1/mailcow.conf" ] && [ -f "$1/docker-compose.yml" ]
}

# The directory of the running mailcow, as Docker Compose recorded it, or the usual one.
detected_mailcow() {
    found=$(docker ps --filter label=com.docker.compose.service=nginx-mailcow \
        --format '{{.Label "com.docker.compose.project.working_dir"}}' 2>/dev/null | head -n 1) || found=
    if [ -n "$found" ] && is_mailcow "$found"; then
        printf '%s\n' "$found"
    elif is_mailcow /opt/mailcow-dockerized; then
        echo /opt/mailcow-dockerized
    fi
}

choose_mailcow() {
    if [ -n "$mailcow_dir" ]; then
        is_mailcow "$mailcow_dir" || fail "No mailcow.conf and docker-compose.yml in $mailcow_dir."
        return 0
    fi
    default=$(detected_mailcow)
    while :; do
        if [ -n "$default" ]; then
            mailcow_dir=$(ask "Where is mailcow installed? [$default] " "$default")
        else
            mailcow_dir=$(ask 'Where is mailcow installed? ' '')
        fi
        if [ -n "$mailcow_dir" ] && is_mailcow "$mailcow_dir"; then
            return 0
        fi
        if [ "$assume_yes" = 1 ]; then
            fail 'The mailcow directory was not found. Pass --mailcow-dir PATH.'
        fi
        echo "No mailcow.conf and docker-compose.yml in '$mailcow_dir'. Try again, or press Ctrl+C to stop." >&2
    done
}

choose_ui_path() {
    if [ -n "$ui_path" ]; then
        return 0
    fi
    host=$(sed -n 's/^MAILCOW_HOSTNAME=//p' "$mailcow_dir/mailcow.conf" | head -n 1)
    host=${host:-your-mailcow-host}
    if [ "$assume_yes" != 1 ]; then
        cat >&2 <<EOF

Where should the Modern UI open?
  1) https://$host/ng/  mailcow's classic interface stays at https://$host/
  2) https://$host/     the classic interface stays at https://$host/index.php
You can change this later with switch-modern-ui.sh in the mailcow directory.
EOF
    fi
    while :; do
        choice=$(ask 'Your choice [1] ' 1)
        case $choice in
            1|/ng/|/ng) ui_path=/ng/; return 0 ;;
            2|/) ui_path=/; return 0 ;;
            *) echo 'Answer 1 or 2.' >&2 ;;
        esac
    done
}

# Puts the tools of this release into the tools directory.
fetch_tools() {
    own=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
    if [ "$own" = "$tools_dir" ] && [ -f "$tools_dir/scripts/manage.py" ]; then
        # Started from the tools directory itself: use the tools as they are.
        return 0
    fi
    if [ -d "$tools_dir/.git" ]; then
        echo "Moving the tools in $tools_dir to $RELEASE" >&2
        (
            cd "$tools_dir"
            if [ -f .git/shallow ]; then
                git fetch --quiet --depth 1 origin tag "$RELEASE"
            else
                git fetch --quiet origin tag "$RELEASE"
            fi
            git checkout --quiet "$RELEASE"
        ) || fail "Could not move the tools in $tools_dir to $RELEASE. Undo local changes there and run this installer again."
    elif [ -e "$tools_dir" ] && [ -n "$(ls -A "$tools_dir" 2>/dev/null)" ]; then
        fail "$tools_dir exists and is not a Git checkout of the tools. Move it away, or pass --tools-dir PATH."
    else
        echo "Downloading the tools to $tools_dir" >&2
        # Git warns that a release tag "is not a commit" and explains the detached HEAD it leaves.
        # Neither is a problem here, so Git's messages are shown only when the download fails.
        if ! messages=$(git clone --quiet --branch "$RELEASE" --depth 1 "$REPOSITORY" "$tools_dir" 2>&1); then
            [ -z "$messages" ] || printf '%s\n' "$messages" >&2
            fail "Could not download the tools from $REPOSITORY."
        fi
    fi
}

main() {
    mailcow_dir=${MAILCOW_DIR:-}
    ui_path=
    tools_dir=/opt/mailcow-modern-ui
    assume_yes=0
    while [ "$#" -gt 0 ]; do
        case $1 in
            --help|-h)
                usage
                return 0
                ;;
            --yes|-y) assume_yes=1 ;;
            --mailcow-dir|--ui-path|--tools-dir)
                if [ "$#" -lt 2 ] || [ -z "$2" ]; then
                    echo "Supply a value after $1." >&2
                    exit 2
                fi
                case $1 in
                    --mailcow-dir) mailcow_dir=$2 ;;
                    --ui-path) ui_path=$2 ;;
                    --tools-dir) tools_dir=$2 ;;
                esac
                shift
                ;;
            *)
                echo "Unknown argument: $1" >&2
                usage >&2
                exit 2
                ;;
        esac
        shift
    done
    case $ui_path in
        ''|/|/ng/) ;;
        *) fail 'The UI path is / or /ng/.' ;;
    esac
    case $tools_dir in
        /*) ;;
        *) fail 'The tools directory must be an absolute path.' ;;
    esac

    for command in git python3 docker; do
        command -v "$command" >/dev/null 2>&1 || fail "$command is required and was not found."
    done
    if [ "$assume_yes" != 1 ] && [ ! -t 0 ] && { [ -z "$mailcow_dir" ] || [ -z "$ui_path" ]; }; then
        fail 'Run this installer from a terminal, or pass --mailcow-dir PATH, --ui-path /ng/ or / and --yes.'
    fi

    choose_mailcow
    mailcow_dir=$(CDPATH='' cd -- "$mailcow_dir" && pwd)
    choose_ui_path
    fetch_tools
    printf '%s\n' "$mailcow_dir" > "$tools_dir/.mailcow-dir"

    echo "Installing mailcow Modern UI $RELEASE in $mailcow_dir" >&2
    python3 "$tools_dir/scripts/manage.py" install --mailcow-dir "$mailcow_dir" --ui-path "$ui_path"

    host=$(sed -n 's/^MAILCOW_HOSTNAME=//p' "$mailcow_dir/mailcow.conf" | head -n 1)
    host=${host:-your-mailcow-host}
    if [ "$ui_path" = / ]; then
        address=https://$host/
    else
        address=https://$host/ng/
    fi
    cat <<EOF

Open $address and sign in with your mailcow account.

To update later, in $mailcow_dir:
  ./update-modern-ui.sh
To change where the Modern UI opens:
  ./switch-modern-ui.sh
EOF
}

main "$@"
