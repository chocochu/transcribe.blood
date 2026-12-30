"""Assemble and verify Apple Silicon packages from the CLI and C library."""

import argparse
import gzip
import hashlib
import io
import os
import re
import shutil
import subprocess
import tarfile
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
UPSTREAM = ROOT / ".phase0/upstream"
REVISION = "fcdf11ce393741db1bf7a84c9d3b6d74c6684866"
STOCK = ROOT / ".phase0/build/src/libtranscribe.dylib"
NAME = "transcribe.blood-macos-arm64"
ARCHIVE = NAME + ".tar.gz"
LIB = "libtranscribe.dylib"
SONAME = "libtranscribe.0.6.dylib"
ALIASES = (SONAME, "libtranscribe.0.6.0.dylib")
RELEASE_TAG = re.compile(r"v(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}")
NOTICES = {
    "LICENSE": "licenses/transcribe.cpp/LICENSE",
    "src/third_party/miniz/LICENSE": "licenses/miniz/LICENSE",
}


def require(condition, message):
    if not condition:
        raise SystemExit(message)


def output(*command, **kwargs):
    return subprocess.check_output(command, text=True, **kwargs).strip()


def checksums(files):
    return "".join(
        f"{hashlib.sha256(data).hexdigest()}  {name}\n" for name, data in sorted(files.items())
    ).encode()


def verify_source(files, toolchain, scratch):
    """Tie the supplied binaries to HEAD only after an independent offline build."""
    revision = output("git", "-C", ROOT, "rev-parse", "HEAD")
    source = scratch / "source"
    source.mkdir()
    archive = subprocess.check_output(["git", "-C", ROOT, "archive", "--format=tar", revision])
    subprocess.run(["tar", "-xf", "-", "-C", source], input=archive, check=True)
    require(
        (source / "package.lock").read_bytes() == files["provenance/package.lock"]
        and (source / "workspace.blood").read_bytes() == (ROOT / "workspace.blood").read_bytes(),
        "Workspace or dependency lock differs from the committed build inputs",
    )
    for name, data in files.items():
        if name.startswith("include/"):
            path = scratch / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)

    # abi/build.sh reads the commit with git rev-parse, even outside the checkout.
    env = {
        "PATH": "/usr/bin:/bin:/usr/sbin:/sbin",
        "HOME": str(Path.home()),
        "BLOOD": str(toolchain / "blood"),
        "BLOOD_NO_VERDICT_CACHE": "1",
        "GIT_DIR": output("git", "-C", ROOT, "rev-parse", "--absolute-git-dir"),
        "MACOSX_DEPLOYMENT_TARGET": "15.0",
        "TRANSCRIBE_INCLUDE": str(scratch / "include"),
    }
    offline = ["/usr/bin/sandbox-exec", "-p", "(version 1)(allow default)(deny network*)"]
    for name, command in (
        ("bin/transcribe", [env["BLOOD"], "--frozen", "build", "asr.main", "--release", "--offline", "-o"]),
        (f"lib/{LIB}", ["/bin/bash", "abi/build.sh"]),
    ):
        binary = scratch / Path(name).name
        subprocess.run([*offline, *command, binary], cwd=source, env=env, check=True)
        require(binary.read_bytes() == files[name], f"{name} differs from the clean build at {revision}")
    require(output("git", "-C", ROOT, "rev-parse", "HEAD") == revision, "HEAD changed during the build")
    return (
        f"Engine source: {revision}\n"
        "CLI and dylib matched an offline rebuild byte for byte.\n"
        f"Compiler: {output(env['BLOOD'], '--version', env=env)}\n"
        f"Clang: {output('/usr/bin/clang', '--version', env=env).splitlines()[0]}\n"
        f"macOS SDK: {output('/usr/bin/xcrun', '--show-sdk-version', env=env)}\n"
    )


def payload(products, verify_in=None):
    files = {
        "bin/transcribe": (products / "transcribe").read_bytes(),
        f"lib/{LIB}": (products / LIB).read_bytes(),
        "INSTALL.md": (HERE / "INSTALL.md").read_bytes(),
        "LICENSE": (ROOT / "LICENSE").read_bytes(),
        "licenses/THIRD_PARTY.md": (ROOT / "THIRD_PARTY.md").read_bytes(),
        "provenance/package.lock": (ROOT / "package.lock").read_bytes(),
    }
    # Use only pinned public headers and notices from upstream.
    archive = subprocess.check_output(
        ["git", "-C", UPSTREAM, "archive", "--format=tar", REVISION, "include", *NOTICES]
    )
    with tarfile.open(fileobj=io.BytesIO(archive)) as upstream:
        for entry in upstream:
            if entry.isfile():
                name = NOTICES.get(entry.name, entry.name)
                files[name] = upstream.extractfile(entry).read()

    toolchain = re.search(r'toolchain:\s*"([0-9.]+)"', (ROOT / "workspace.blood").read_text())
    require(toolchain, "Missing Blood toolchain version in workspace.blood")
    version = toolchain[1]
    blood = Path.home() / ".blood/toolchains" / f"v{version}"
    for name in ("LICENSE", "THIRD-PARTY-NOTICES.md", "UNICODE-LICENSE.txt"):
        files[f"licenses/blood/{name}"] = (blood / name).read_bytes()
    source = (
        verify_source(files, blood, verify_in)
        if verify_in
        else "SHA256SUMS identifies both supplied binaries. Their source revision is unverified.\n"
    )
    files["provenance/inputs.txt"] = (
        "transcribe.blood local prebuilt candidate, arm64 macOS 15.0 target\n"
        f"{source}"
        f"Workspace toolchain: Blood {version} (see package.lock for dependencies)\n"
        f"Public headers: handy-computer/transcribe.cpp v0.6.0 at {REVISION}\n"
        f"Header ABI: {files['include/transcribe.abihash'].decode().strip()}\n"
        f"Install name: @rpath/{SONAME}\n"
    ).encode()
    aliases = {f"lib/{name}": files[f"lib/{LIB}"] for name in ALIASES}
    files["SHA256SUMS"] = checksums(files | aliases)
    return files


def write_archive(path, root, files, aliases=()):
    # Construct entries from bytes to exclude host paths, timestamps, xattrs and user IDs.
    with (
        path.open("xb") as output,
        gzip.GzipFile(filename="", fileobj=output, mode="wb", mtime=0, compresslevel=9) as stream,
        tarfile.open(fileobj=stream, mode="w", format=tarfile.USTAR_FORMAT) as tar,
    ):
        for name, data in sorted(files.items()):
            entry = tarfile.TarInfo(f"{root}/{name}")
            entry.size = len(data)
            entry.mode = 0o755 if name.startswith(("bin/", "lib/")) else 0o644
            tar.addfile(entry, io.BytesIO(data))
        for alias in aliases:
            entry = tarfile.TarInfo(f"{root}/lib/{alias}")
            entry.type, entry.linkname, entry.mode = tarfile.SYMTYPE, LIB, 0o777
            tar.addfile(entry)


def changelog(tag, cli, sdk):
    repo = os.environ.get("GITHUB_REPOSITORY", "chocochu/transcribe.blood")
    url = f"{os.environ.get('GITHUB_SERVER_URL', 'https://github.com')}/{repo}"
    # Release pages resolve relative links differently from the repository.
    notes = (ROOT / "RELEASE_NOTES.md").read_text().strip()
    notes = re.sub(r"\]\((?![a-zA-Z][\w+.-]*:|/|#)", f"]({url}/blob/{tag}/", notes)

    # Include direct commits and squash merges, even in repositories with no PRs.
    tags = output("git", "-C", ROOT, "tag", "--merged", "HEAD", "--no-contains", "HEAD", "--sort=-v:refname")
    previous = next((t for t in tags.splitlines() if RELEASE_TAG.fullmatch(t)), None)
    lines = [
        notes,
        "",
        "## Downloads for Apple Silicon",
        "",
        f"- **CLI** · `{cli}` contains the `transcribe` command.",
        f"- **C SDK** · `{sdk}` contains `libtranscribe.dylib` and the public headers.",
        f"- **Full package** · `{ARCHIVE}` includes both, installation instructions and build details.",
        "",
        "Model weights are downloaded separately. Use `SHA256SUMS` to verify the downloads.",
        "",
        f"## Changelog for {tag}",
        "",
    ]
    if previous:
        lines.append(f"[All changes since {previous}]({url}/compare/{previous}...{tag})")
    else:
        lines.append(f"Initial release · [Full history]({url}/commits/{tag})")
    revision = f"{previous}..HEAD" if previous else "HEAD"
    commits = output("git", "-C", ROOT, "log", "--no-merges", "--format=%H %s", revision)
    lines.append("")
    for commit in commits.splitlines():
        sha, _, subject = commit.partition(" ")
        subject = re.sub(r"([\\`*_\[\]<>@])", r"\\\1", subject)
        lines.append(f"- {subject} ([{sha[:7]}]({url}/commit/{sha}))")
    return ("\n".join(lines) + "\n").encode()


def release_assets(directory, files, tag):
    # Use the same verified bytes in all downloads. Keep the Homebrew layout.
    base = f"transcribe-blood-{tag[1:]}"
    notices = {name: data for name, data in files.items() if name == "LICENSE" or name.startswith("licenses/")}
    cli = directory / f"{base}-arm64-macos.tar.gz"
    sdk = directory / f"{base}-sdk-arm64-macos.tar.gz"
    library = {name: data for name, data in files.items() if name.startswith(("lib/", "include/", "provenance/"))}
    write_archive(cli, "transcribe-blood", notices | {"bin/transcribe": files["bin/transcribe"]})
    write_archive(sdk, "transcribe-blood-sdk", notices | library, ALIASES)
    (directory / "INSTALL.md").write_bytes(files["INSTALL.md"])
    (directory / "CHANGELOG.md").write_bytes(changelog(tag, cli.name, sdk.name))
    (directory / "SHA256SUMS").write_bytes(checksums({p.name: p.read_bytes() for p in directory.iterdir()}))


def inspect(path):
    require(output("lipo", "-archs", path) == "arm64", f"{path}: expected arm64 only")
    commands = output("otool", "-l", path)
    dependencies = [line.strip() for line in output("otool", "-L", path).splitlines()[1:]]
    if path.name == LIB:
        identity = f"@rpath/{SONAME} (compatibility version 0.6.0, current version 0.6.0)"
        require(
            dependencies and dependencies.pop(0) == identity and "LC_ID_DYLIB" in commands,
            f"{path}: expected {identity}",
        )
    for dependency in dependencies:
        require(
            dependency.startswith(("/usr/lib/", "/System/Library/Frameworks/")) and "/../" not in dependency,
            f"{path}: unexpected dependency {dependency}",
        )
    require(
        "LC_RPATH" not in commands and "LC_DYLD_ENVIRONMENT" not in commands,
        f"{path}: unexpected loader search path or environment",
    )
    require(
        re.search(r"platform (1|MACOS)\s+minos 15\.0(?:\.0)?\s", commands),
        f"{path}: expected macOS 15.0 target",
    )
    require(any("/Metal.framework/" in dep for dep in dependencies), f"{path}: missing Metal")
    require(
        not re.search(r"^_gg(ml|uf)_", output("nm", "-j", path), re.MULTILINE),
        f"{path}: unexpected ggml or gguf C symbol",
    )
    subprocess.run(["codesign", "--verify", "--strict", path], check=True)


def exports(path):
    return {s for s in output("nm", "-gUj", path).splitlines() if s.startswith("_transcribe_")}


def rehearse(directory, temp):
    subprocess.run(["shasum", "-a", "256", "-c", ARCHIVE + ".sha256"], cwd=directory, check=True)
    subprocess.run(["tar", "-xzf", directory / ARCHIVE], cwd=temp, check=True)
    package = temp / NAME
    subprocess.run(["shasum", "-a", "256", "-c", "--quiet", "SHA256SUMS"], cwd=package, check=True)
    library = package / "lib" / LIB
    cli = package / "bin/transcribe"
    for alias in ALIASES:
        require((library.parent / alias).readlink() == Path(LIB), f"Wrong alias {alias}")
    inspect(cli)
    inspect(library)
    expected, actual = exports(STOCK), exports(library)
    require(
        len(expected) == 171 and expected == actual,
        f"v0.6.0 exports differ: expected {len(expected)}, mismatch {sorted(expected ^ actual)}",
    )

    # Compile one conventional @rpath client against stock. Only its location changes.
    stock = temp / "stock"
    (stock / "bin").mkdir(parents=True)
    (stock / "lib").symlink_to(STOCK.parent)
    client = stock / "bin/client"
    subprocess.run(
        [
            "clang",
            "-arch",
            "arm64",
            "-I",
            package / "include",
            HERE / "client.c",
            STOCK,
            "-Wl,-rpath,@executable_path/../lib",
            "-o",
            client,
        ],
        check=True,
    )
    home = temp / "empty"
    home.mkdir()
    clean = {"cwd": home, "env": {"HOME": str(home), "TMPDIR": f"{home}/", "PATH": "/usr/bin:/bin"}}
    subprocess.run([client, STOCK], check=True, **clean)
    relocated = package / "bin/client"
    shutil.copy(client, relocated)
    profile = """
        (version 1)
        (allow default)
        (deny file-read* (subpath (param "ROOT")))
        (allow file-read* (subpath (param "PACKAGE")) (subpath (param "HOME")))
    """
    isolated = [
        "/usr/bin/sandbox-exec",
        "-D",
        f"ROOT={ROOT}",
        "-D",
        f"PACKAGE={package}",
        "-D",
        f"HOME={home}",
        "-p",
        profile,
    ]
    subprocess.run([*isolated, "/bin/test", "!", "-r", HERE / "client.c"], check=True, **clean)
    subprocess.run([*isolated, relocated, library], check=True, **clean)
    require("--model" in output(*isolated, cli, "--help", **clean), "Missing CLI --model option")
    subprocess.run([client, STOCK], check=True, **clean)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--verify-source", action="store_true", help="rebuild HEAD offline and require identical binaries"
    )
    parser.add_argument("--release-tag", help="verify source and also package the CLI and SDK for vMAJOR.MINOR.PATCH")
    parser.add_argument("products", type=Path, help=f"directory with transcribe and {LIB}")
    parser.add_argument("destination", type=Path, help="new directory for archive and SHA-256")
    args = parser.parse_args()
    if args.release_tag is not None:
        if not RELEASE_TAG.fullmatch(args.release_tag):
            parser.error("expected a release tag like v0.1.0")
        args.verify_source = True
    destination = args.destination.absolute()
    require(not destination.exists(), f"{destination} already exists")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="transcribe rehearsal ", dir=destination.parent) as scratch:
        temp = Path(scratch).resolve()
        files = payload(args.products, temp if args.verify_source else None)
        dist = temp / "dist"
        dist.mkdir()
        write_archive(dist / ARCHIVE, NAME, files, ALIASES)
        (dist / (ARCHIVE + ".sha256")).write_bytes(checksums({ARCHIVE: (dist / ARCHIVE).read_bytes()}))
        rehearse(dist, temp)
        if args.release_tag:
            release_assets(dist, files, args.release_tag)
        dist.rename(destination)
    print(destination / ARCHIVE)


if __name__ == "__main__":
    try:
        main()
    except (OSError, subprocess.CalledProcessError) as error:
        raise SystemExit(str(error))
