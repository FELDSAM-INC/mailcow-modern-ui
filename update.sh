#!/bin/sh
# Updates an existing mailcow Modern UI installation. Run it without options on the mailcow
# host, as /opt/mailcow-modern-ui/update.sh or as update-modern-ui.sh in the mailcow directory.
set -eu

usage() {
    cat <<'EOF'
Update an existing mailcow Modern UI installation.

On the mailcow host:
  update.sh [--mailcow-dir PATH] [--no-self-update]
            [--keep-images | --release-images | --api-image REF --ui-image REF]
  Moves these tools to the newest release, then updates the API and the UI. Images
  pinned by digest, as the installer pins them, move to that release's pair. An image
  tag you chose yourself, such as :latest, is pulled again and kept.
    --no-self-update   keep these tools at their version
    --keep-images      pull the configured images again, also those pinned by digest
    --release-images   set both images to this version's pair, also those with a tag
  The mailcow directory is --mailcow-dir, MAILCOW_DIR, the directory this command is
  linked into, the current directory, or the one saved by install.sh.
  update.sh --refresh-dockerapi-ca [--mailcow-dir PATH]
  Does nothing since version 1.2.0, which no longer checks dockerapi's certificate.
  Kept so that notes and scripts written for earlier versions do not fail.

On the Ansible controller:
  update.sh --inventory FILE [ansible-playbook options, such as --limit HOST]
  The playbook applies the inventory image settings or this installer's release pair.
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

# Reads version tags (vX.Y.Z), one a line, and prints them oldest first.
sorted() {
    sed 's/^v//' | sort -t. -k1,1n -k2,2n -k3,3n | sed 's/^/v/'
}

# Prints the newest release when it is newer than the release these tools are at. Prints
# nothing when the tools are current, are not a Git checkout or are not at a release tag.
newer_release() {
    cd "$tools_dir"
    if [ ! -e .git ] || [ "$(git rev-parse --show-toplevel 2>/dev/null)" != "$tools_dir" ]; then
        echo 'These tools are not a Git checkout, so they stay at their version.' >&2
        return 0
    fi
    if ! current=$(git describe --tags --exact-match HEAD 2>/dev/null); then
        echo 'These tools are not at a release tag, so they stay as they are.' >&2
        return 0
    fi
    if ! tags=$(git ls-remote --tags origin 2>/dev/null); then
        echo 'Could not look for a newer release. Check the network, or run again with --no-self-update to update with the tools as they are.' >&2
        return 1
    fi
    latest=$(printf '%s\n' "$tags" |
        sed -n 's|^.*refs/tags/\(v[0-9][0-9]*\.[0-9][0-9]*\.[0-9][0-9]*\)$|\1|p' | sorted | tail -n 1)
    base=${current%%-*}
    if [ -z "$latest" ] || [ "$latest" = "$current" ]; then
        return 0
    fi
    # A preview is older than the release of its version.
    if [ "$(printf '%s\n%s\n' "$base" "$latest" | sorted | tail -n 1)" = "$latest" ] &&
        { [ "$latest" != "$base" ] || [ "$current" != "$base" ]; }; then
        printf '%s\n' "$latest"
    fi
}

main() {
    tools_dir=$(real_directory "$0")
    case ${1:-} in
        --help|-h)
            usage
            return 0
            ;;
        --inventory|-i)
            if [ "$#" -lt 2 ] || [ -z "$2" ]; then
                echo 'Supply an inventory file after --inventory.' >&2
                exit 2
            fi
            inventory=$2
            shift 2
            exec ansible-playbook -i "$inventory" "$tools_dir/ansible/update.yml" "$@"
            ;;
    esac

    mailcow_dir=
    self_update=1
    action=update
    count=$#
    while [ "$count" -gt 0 ]; do
        argument=$1
        shift
        count=$((count - 1))
        case $argument in
            --no-self-update) self_update=0 ;;
            --refresh-dockerapi-ca) action=refresh-dockerapi-ca ;;
            --mailcow-dir)
                if [ "$count" -eq 0 ] || [ -z "$1" ]; then
                    echo 'Supply a directory after --mailcow-dir.' >&2
                    exit 2
                fi
                mailcow_dir=$1
                shift
                count=$((count - 1))
                ;;
            --mailcow-dir=*) mailcow_dir=${argument#--mailcow-dir=} ;;
            *) set -- "$@" "$argument" ;;
        esac
    done
    root=$(mailcow_directory)

    if [ "$action" = update ] && [ "$self_update" = 1 ]; then
        newer=$(newer_release)
        if [ -n "$newer" ]; then
            echo "Moving the Modern UI tools to $newer" >&2
            (
                cd "$tools_dir"
                if [ -f "$(git rev-parse --git-dir)/shallow" ]; then
                    git fetch --quiet --depth 1 origin tag "$newer"
                else
                    git fetch --quiet origin tag "$newer"
                fi
                git checkout --quiet "$newer"
            ) || fail "Could not move the tools in $tools_dir to $newer. Undo local changes there, or run again with --no-self-update."
            exec "$tools_dir/update.sh" --no-self-update --mailcow-dir "$root" "$@"
        fi
    fi
    exec python3 "$tools_dir/scripts/manage.py" "$action" --mailcow-dir "$root" "$@"
}

# The whole script is read before it runs: an update replaces this file.
main "$@"
