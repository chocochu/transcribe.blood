#!/bin/sh
# Install the transcribe.blood CLI from GitHub Releases.
set -eu

die() {
    printf 'transcribe.blood: %s\n' "$*" >&2
    exit 1
}

download() {
    curl -qfsSL --proto '=https' --retry 3 --connect-timeout 15 -o "$2" "$1" ||
        die "Could not download $1"
}

sha256() {
    if command -v sha256sum >/dev/null 2>&1; then
        sum=$(sha256sum < "$1") || exit 1
    else
        sum=$(shasum -a 256 < "$1") || exit 1
    fi
    printf '%s\n' "${sum%% *}"
}

main() {
    releases=https://github.com/chocochu/transcribe.blood/releases
    manifest=$releases/latest/download/SHA256SUMS
    prefix=${HOME:+$HOME/.local}
    version=
    while [ "$#" -gt 0 ]; do
        case $1 in
            --prefix) prefix=${2:?Expected --prefix DIR} ;;
            --version)
                version=${2:-}
                version=${version#v}
                printf '%s\n' "$version" | awk 'NR != 1 || !/^[0-9]+\.[0-9]+\.[0-9]+$/ { exit 1 }' ||
                    die 'Expected --version X.Y.Z'
                manifest=$releases/download/v$version/SHA256SUMS
                ;;
            -h|--help)
                echo 'Usage: sh install.sh [--prefix DIR] [--version X.Y.Z]'
                echo 'Installs the latest CLI in ~/.local/bin by default.'
                exit 0 ;;
            *) die "Unknown option $1. Use --help for usage." ;;
        esac
        shift 2
    done
    case $prefix in
        /*) ;;
        *) die 'Provide an absolute path for --prefix.' ;;
    esac

    platform=$(uname -sm)
    case $platform in
        'Darwin arm64')
            macos=$(sw_vers -productVersion)
            [ "${macos%%.*}" -ge 15 ] || die 'macOS 15 or later is required.'
            target=arm64-macos ;;
        'Linux x86_64') target=x86_64-linux ;;
        *) die "Unsupported platform: $platform. Use Apple Silicon macOS 15+ or x86_64 Linux." ;;
    esac

    command -v sha256sum >/dev/null 2>&1 || command -v shasum >/dev/null 2>&1 ||
        die 'Install sha256sum or shasum to verify the download.'

    mkdir -p "$prefix/bin"
    tmp=$(mktemp -d "$prefix/bin/.transcribe-blood.XXXXXXXX")
    trap 'rm -rf "$tmp"' EXIT
    trap 'exit 1' HUP INT TERM

    # The latest manifest identifies both the version and the exact CLI archive.
    # Use the tag for the second request even if a new release just went live.
    download "$manifest" "$tmp/SHA256SUMS"
    awk -v target="$target" '
        $2 ~ ("^transcribe-blood-[0-9]+[.][0-9]+[.][0-9]+-" target "[.]tar[.]gz$") {
            if (NF != 2 || length($1) != 64 || $1 !~ /^[0-9a-f]+$/) exit 1
            print $1, $2
            matches++
        }
        END { if (matches != 1) exit 1 }
    ' "$tmp/SHA256SUMS" > "$tmp/cli" || die "Expected one SHA-256 checksum for the $target CLI."
    read -r expected archive < "$tmp/cli"
    release=${archive#transcribe-blood-}
    release=${release%%-*}
    [ -z "$version" ] || [ "$version" = "$release" ] || die "Expected version $version, got $release."

    printf 'Downloading transcribe.blood %s (%s)\n' "$release" "$target"
    download "$releases/download/v$release/$archive" "$tmp/$archive"
    [ "$(sha256 "$tmp/$archive")" = "$expected" ] || die "SHA-256 mismatch for $archive."
    tar -xzf "$tmp/$archive" -C "$tmp" \
        transcribe-blood/bin/transcribe transcribe-blood/LICENSE transcribe-blood/licenses
    pkg=$tmp/transcribe-blood
    cli=$pkg/bin/transcribe
    [ -f "$cli" ] && [ ! -L "$cli" ] && [ -x "$cli" ] || die "Missing executable in $archive."
    "$cli" --help >/dev/null || die 'The downloaded CLI cannot run on this system.'

    bin=$prefix/bin/transcribe
    docs=$prefix/share/doc/transcribe-blood
    # Never copy notices through a link into an unrelated file.
    if [ -e "$docs" ] || [ -L "$docs" ]; then
        links=$(find "$docs" -type l -print)
        [ -z "$links" ] || die "Refusing to follow symlinks in $docs."
    fi
    # Only replace an unchanged executable from a previous installation.
    if [ -e "$bin" ] || [ -L "$bin" ]; then
        [ -f "$bin" ] && [ ! -L "$bin" ] && [ -f "$docs/transcribe.sha256" ] &&
            current=$(sha256 "$bin") && [ "$current" = "$(cat "$docs/transcribe.sha256")" ] ||
            die "Refusing to replace $bin. Choose another --prefix."
    fi
    mkdir -p "$docs"
    cp -R "$pkg/LICENSE" "$pkg/licenses" "$docs/"
    sha256 "$cli" > "$tmp/transcribe.sha256"
    mv -f "$cli" "$bin"
    mv -f "$tmp/transcribe.sha256" "$docs/"
    printf 'Installed transcribe.blood %s at %s\n' "$release" "$bin"
    if [ "$(command -v transcribe || :)" != "$bin" ]; then
        quoted=$(printf '%s' "$prefix/bin" | sed "s/'/'\\\\''/g")
        printf "To use this installation, run\n  export PATH='%s':\$PATH\n" "$quoted"
    fi
    echo 'Run transcribe models list to see available models.'
}

# Delay installation until the whole function has been received over the pipe.
main "$@"
