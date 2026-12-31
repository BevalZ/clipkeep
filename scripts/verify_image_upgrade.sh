#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."
old_commit=f9823098cd8b554442f51fc1c26c7defaf19554c
new_commit=ac3b786a2f8e2ed32dd4a39d107698323b2e05bc
for commit in "$old_commit" "$new_commit"; do
    if ! git cat-file -e "$commit^{commit}" 2>/dev/null; then
        echo "Missing $commit. Run in a clone with the history of v0.20.0 and v0.21.0." >&2
        exit 1
    fi
done

work=$(mktemp -d "${TMPDIR:-/tmp}/clipferry-image-upgrade.XXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
mkdir "$work/data"
cp native/core-tests/src/image_upgrade.rs "$work/"

build_probe() {
    local version=$1 commit=$2
    local dir="$work/$version" core="$work/$version/native/core-tests"
    printf 'Building %s (%s)\n' "$version" "$commit"
    mkdir "$dir"
    git archive "$commit" native/src native/core-tests/{Cargo.toml,Cargo.lock,src/lib.rs} |
        tar -x -C "$dir"
    cp "$work/image_upgrade.rs" "$core/src/"
    mv "$core/src/lib.rs" "$core/src/main.rs"
    cat >> "$core/src/main.rs" <<'RS'

mod image_upgrade;

fn main() {
    use image_upgrade::Step::*;
    let step = match std::env::args().nth(1).as_deref() {
        Some("seed") => Seed,
        Some("upgrade") => Upgrade,
        Some("rollback") => Rollback,
        Some("reopen") => Reopen,
        _ => panic!("unknown upgrade step"),
    };
    image_upgrade::run(std::path::Path::new(env!("PROBE_DATA")), step);
}
RS
    PROBE_DATA="$work/data" cargo build --quiet --locked \
        --manifest-path "$core/Cargo.toml" --target-dir "$dir/target"
}

build_probe v0.20.0 "$old_commit"
build_probe v0.21.0 "$new_commit"

old="$work/v0.20.0/target/debug/clipkeep-core-tests"
new="$work/v0.21.0/target/debug/clipkeep-core-tests"
"$old" seed
"$new" upgrade
"$old" rollback
"$new" reopen
