#!/bin/sh
set -eu

tools_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
case ${1:-} in
    --help|-h)
        cat <<'EOF'
Update an existing mailcow Modern UI installation.

On the mailcow host:
  update.sh [--mailcow-dir PATH] [--release-images | --api-image REF --ui-image REF]
  The directory defaults to MAILCOW_DIR or the current directory. By default the
  updater pulls the configured images. --release-images uses this installer's release pair.
  update.sh --refresh-dockerapi-ca [--mailcow-dir PATH]
  Refresh the public dockerapi certificate after it rotates. Services keep running.

On the Ansible controller:
  update.sh --inventory FILE [ansible-playbook options, such as --limit HOST]
  The playbook applies the inventory image settings or this installer's release pair.
EOF
        ;;
    --refresh-dockerapi-ca)
        shift
        exec python3 "$tools_dir/scripts/manage.py" refresh-dockerapi-ca --mailcow-dir "${MAILCOW_DIR:-.}" "$@"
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
    *)
        exec python3 "$tools_dir/scripts/manage.py" update --mailcow-dir "${MAILCOW_DIR:-.}" "$@"
        ;;
esac
