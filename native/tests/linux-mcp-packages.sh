#!/bin/bash
# Run only on a disposable GitHub-hosted VM. Never replace an existing installation.
set -euo pipefail
[[ ${RUNNER_ENVIRONMENT:-} == github-hosted && ${RUNNER_OS:-} == Linux ]]
[[ $# == 1 && $(uname -m) == x86_64 ]]
umask 022
bundle=$(realpath "$1")
deb=("$bundle"/deb/*.deb)
image=("$bundle"/appimage/*.AppImage)
[[ ${#deb[@]} == 1 && ${#image[@]} == 1 ]]
[[ $(dpkg-deb -f "${deb[0]}" Package) == clipkeep ]]
[[ $(dpkg-deb -f "${deb[0]}" Architecture) == amd64 ]]
if dpkg-query -W clipkeep 2>/dev/null || command -v clipkeep || command -v clipferry-mcp; then
    echo "Refusing to replace an existing installation" >&2
    exit 1
fi
chmod +x "${image[0]}"
sha256sum "${deb[0]}" "${image[0]}"
work=$(mktemp -d)
chmod 755 "$work"
cp native/tests/mcp-client-smoke.sh native/tests/mcp_client_smoke.py native/tests/mcp_desktop_x11.py "$work/"
/usr/bin/python3 -m venv --system-site-packages "$work/sdk"
"$work/sdk/bin/python" -m pip install --disable-pip-version-check 'mcp==1.30.0'
dpkg-deb -x "${deb[0]}" "$work/deb"
(cd "$work" && "${image[0]}" --appimage-extract 'usr/bin/clip*')
for root in "$work/deb" "$work/squashfs-root"; do
    test -x "$root/usr/bin/clipkeep"
    python3 -B native/tests/mcp_stdio_smoke.py "$root/usr/bin/clipferry-mcp"
done

check_stopped() {
    sudo -u "$account" test ! -e "$data/mcp/clipferry.sock"
    sudo -u "$account" test ! -e "$profile/config/autostart/clipkeep.desktop"
    if pgrep -u "$account" -x 'clipkeep|clipferry-mcp|ClipFerry.AppIm'; then
        echo "Unexpected process after exit" >&2
        exit 1
    fi
}

exercise() {
    local kind=$1 account="cf-$1" profile data app phase installed file
    sudo useradd --no-create-home --shell /usr/sbin/nologin "$account"
    profile=$(sudo -u "$account" mktemp -d /tmp/clipferry-mcp.XXXXXXXX)
    data="$profile/data/com.clipkeep.clipboard"
    for phase in installed reinstalled; do
        echo "::group::$kind $phase"
        if [[ $kind == deb ]]; then
            sudo dpkg --install "${deb[0]}"
            app=/usr/bin/clipkeep
            cmp "$work/deb$app" "$app"
            cmp "$work/deb/usr/bin/clipferry-mcp" /usr/bin/clipferry-mcp
            grep -qx 'Exec=clipkeep' /usr/share/applications/clipkeep.desktop
        else
            app="$profile/ClipFerry.AppImage"
            sudo install -o "$account" -m 755 "${image[0]}" "$app"
            sudo cmp "${image[0]}" "$app"
        fi
        if [[ $phase == reinstalled ]]; then
            check_stopped
            sudo -u "$account" sha256sum --strict --check "$work/$kind.sha256"
        fi
        (cd "$work" && sudo unshare --net runuser -u "$account" -- \
            env -i PATH="$work/sdk/bin:/usr/bin:/bin" timeout 140 \
            bash mcp-client-smoke.sh "$app" "$phase" "$profile")
        check_stopped
        sudo -u "$account" sha256sum "$data/settings.json" "$data/clipkeep.db" | tee "$work/$kind.sha256" > /dev/null
        if [[ $kind == deb ]]; then
            sudo dpkg --remove clipkeep
            if dpkg-query -W -f='${db:Status-Status}' clipkeep 2>/dev/null | grep -qx installed; then
                exit 1
            fi
            while IFS= read -r -d '' file; do
                installed=${file#"$work/deb"}
                [[ ! -e $installed && ! -L $installed ]]
            done < <(find "$work/deb" \( -type f -o -type l \) -print0)
        else
            sudo -u "$account" rm -- "$app"
            sudo -u "$account" test ! -e "$app"
        fi
        check_stopped
        sudo -u "$account" sha256sum --strict --check "$work/$kind.sha256"
        echo "PASS $kind removed, binaries, processes and endpoint gone, settings and database unchanged"
        echo "::endgroup::"
    done
}

exercise deb
exercise appimage
