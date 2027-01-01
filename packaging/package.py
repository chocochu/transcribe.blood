"""Assemble and verify release packages (macOS arm64, Linux x86_64, Windows x86_64)."""

import argparse
import gzip
import hashlib
import io
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.append(str(ROOT / "bench/shared"))
from paths import STOCK, UPSTREAM

REVISION = "fcdf11ce393741db1bf7a84c9d3b6d74c6684866"
RELEASE_TAG = re.compile(r"v(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}")
NOTICES = {
    "LICENSE": "licenses/transcribe.cpp/LICENSE",
    "src/third_party/miniz/LICENSE": "licenses/miniz/LICENSE",
}

TARGETS = {
    "macos-arm64": {
        "os": "macos",
        "label": "Apple Silicon (macOS 15+, Metal)",
        "full_name": "transcribe.blood-macos-arm64",
        "ext": ".tar.gz",
        "cli_suffix": "arm64-macos.tar.gz",
        "sdk_suffix": "sdk-arm64-macos.tar.gz",
        "cli_bin": "transcribe",
        "lib_name": "libtranscribe.dylib",
        "extra_libs": (),
        "aliases": ("libtranscribe.0.6.dylib", "libtranscribe.0.6.0.dylib"),
        "target_desc": "arm64 macOS 15.0 target",
        "linkage_note": "Install name: @rpath/libtranscribe.0.6.dylib\n",
    },
    "linux-x86_64": {
        "os": "linux",
        "label": "Linux x86-64 (NVIDIA CUDA 7.5+ & CPU)",
        "full_name": "transcribe.blood-linux-x86_64",
        "ext": ".tar.gz",
        "cli_suffix": "x86_64-linux.tar.gz",
        "sdk_suffix": "sdk-x86_64-linux.tar.gz",
        "cli_bin": "transcribe",
        "lib_name": "libtranscribe.so",
        "extra_libs": (),
        "aliases": ("libtranscribe.so.0.6", "libtranscribe.so.0.6.0"),
        "target_desc": "x86_64 Linux target",
        "linkage_note": "SONAME: libtranscribe.so.0.6\n",
    },
    "windows-x86_64": {
        "os": "windows",
        "label": "Windows x86-64 (CPU: TinyASR & Silero VAD)",
        "full_name": "transcribe.blood-windows-x86_64",
        "ext": ".zip",
        "cli_suffix": "x86_64-windows.zip",
        "sdk_suffix": "sdk-x86_64-windows.zip",
        "cli_bin": "transcribe.exe",
        "lib_name": "transcribe.dll",
        "extra_libs": ("transcribe_runtime.dll", "transcribe.lib"),
        "aliases": (),
        "target_desc": "x86_64 Windows target (CPU)",
        "linkage_note": "Runtime library: transcribe_runtime.dll (keep beside transcribe.dll)\n",
    },
}

LINUX_ALLOWED_LIBS = {
    "libc.so.6",
    "libm.so.6",
    "libdl.so.2",
    "libpthread.so.0",
    "librt.so.1",
    "ld-linux-x86-64.so.2",
    "libgcc_s.so.1",
}
POSIX_NET_RE = re.compile(
    r"^_?(socket|socketpair|connect|bind|listen|accept|getaddrinfo|gethostbyname|send|sendto|sendmsg|recv|recvfrom|recvmsg)(@.*)?$"
)
WIN_BANNED_DLLS = {"winhttp.dll", "wininet.dll", "dnsapi.dll"}
WIN_BANNED_DNS = {"getaddrinfo", "getaddrinfow", "getaddrinfoexw", "gethostbyname", "getnameinfo"}


def detect_target():
    machine = platform.machine().lower()
    if sys.platform == "darwin" and machine in ("arm64", "aarch64"):
        return "macos-arm64"
    if sys.platform.startswith("linux") and machine in ("x86_64", "amd64"):
        return "linux-x86_64"
    if sys.platform == "win32" and machine in ("amd64", "x86_64"):
        return "windows-x86_64"
    raise SystemExit(f"Unsupported host platform: {sys.platform} ({machine})")


def require(condition, message):
    if not condition:
        raise SystemExit(message)


def output(*command, **kwargs):
    return subprocess.check_output(command, text=True, **kwargs).strip()


def checksums(files):
    return "".join(
        f"{hashlib.sha256(data).hexdigest()}  {name}\n" for name, data in sorted(files.items())
    ).encode()


def parse_checksum_file(path):
    entries = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        digest, sep, name = line.partition("  ")
        require(sep == "  " and len(digest) == 64, f"Malformed checksum line in {path}: {line!r}")
        entries[name] = digest.lower()
    return entries


def verify_checksum_file(path, root):
    entries = parse_checksum_file(path)
    require(entries, f"Empty checksum file: {path}")
    for name, expected in entries.items():
        target = root / name
        require(target.is_file(), f"Missing checksummed file: {name}")
        actual = hashlib.sha256(target.read_bytes()).hexdigest()
        require(actual == expected, f"Checksum mismatch for {name}: expected {expected}, got {actual}")


def find_blood_toolchain(version):
    candidates = []
    if os.environ.get("TRANSCRIBE_BLOOD_DIR"):
        candidates.append(Path(os.environ["TRANSCRIBE_BLOOD_DIR"]))
    candidates.append(Path.home() / ".blood/toolchains" / f"v{version}")
    found = shutil.which(os.environ.get("BLOOD", "blood"))
    if found:
        exe = Path(found).resolve()
        candidates.append(exe.parent.parent if exe.parent.name == "bin" else exe.parent)
        candidates.append(exe.parent)
    for base in candidates:
        if base.is_dir() and find_blood_binary(base):
            return base
    raise SystemExit(
        f"Missing Blood v{version} toolchain (set TRANSCRIBE_BLOOD_DIR or install under ~/.blood/toolchains/v{version})"
    )


def find_blood_binary(toolchain):
    names = ("bin/blood.exe", "blood.exe", "blood", "bin/blood") if sys.platform == "win32" else ("blood", "bin/blood")
    for rel in names:
        candidate = toolchain / rel
        if candidate.is_file():
            return candidate
    return None


def read_blood_license(toolchain, name):
    direct = toolchain / name
    if direct.is_file():
        return direct.read_bytes()
    matches = sorted(p for p in toolchain.rglob(name) if p.is_file())
    require(matches, f"Missing Blood license file {name} under {toolchain}")
    return matches[0].read_bytes()


def extract_tar_bytes(data, destination):
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:*") as tar:
        if hasattr(tarfile, "data_filter"):
            tar.extractall(destination, filter="data")
        else:
            tar.extractall(destination)


def verify_source(target_name, files, toolchain, scratch):
    """Tie the supplied binaries to HEAD only after an independent offline build."""
    spec = TARGETS[target_name]
    revision = output("git", "-C", ROOT, "rev-parse", "HEAD")
    source = scratch / "source"
    source.mkdir()
    archive = subprocess.check_output(["git", "-C", ROOT, "archive", "--format=tar", revision])
    extract_tar_bytes(archive, source)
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

    blood_bin = find_blood_binary(toolchain)
    require(blood_bin is not None, f"Missing blood executable under {toolchain}")
    git_dir = output("git", "-C", ROOT, "rev-parse", "--absolute-git-dir")
    cli_rel = f"bin/{spec['cli_bin']}"
    lib_rel = f"lib/{spec['lib_name']}"

    extra_provenance = []
    if target_name == "macos-arm64":
        env = {
            "PATH": "/usr/bin:/bin:/usr/sbin:/sbin",
            "HOME": str(Path.home()),
            "BLOOD": str(blood_bin),
            "BLOOD_NO_VERDICT_CACHE": "1",
            "GIT_DIR": git_dir,
            "MACOSX_DEPLOYMENT_TARGET": "15.0",
            "TRANSCRIBE_INCLUDE": str(scratch / "include"),
            "TRANSCRIBE_OFFLINE": "1",
        }
        if os.environ.get("BLOOD_CPU"):
            env["BLOOD_CPU"] = os.environ["BLOOD_CPU"]
        offline = ["/usr/bin/sandbox-exec", "-p", "(version 1)(allow default)(deny network*)"]
        cli_cmd = [*offline, str(blood_bin), "--frozen", "build", "asr.main", "--release", "--offline", "-o"]
        lib_cmd = [*offline, "/bin/bash", "abi/build.sh"]
        clang_cmd = "/usr/bin/clang"
        extra_provenance.append(f"macOS SDK: {output('/usr/bin/xcrun', '--show-sdk-version', env=env)}\n")
    elif target_name == "linux-x86_64":
        fatbin = ROOT / "native/compute/cuda/kernels.fatbin"
        if fatbin.is_file():
            fatbin_bytes = fatbin.read_bytes()
            dst_fatbin = source / "native/compute/cuda/kernels.fatbin"
            dst_fatbin.write_bytes(fatbin_bytes)
            extra_provenance.append(
                f"CUDA kernels: kernels.fatbin (sha256 {hashlib.sha256(fatbin_bytes).hexdigest()})\n"
            )
            nvcc = os.environ.get("NVCC") or shutil.which("nvcc")
            if nvcc:
                nvcc_ver = [ln for ln in output(nvcc, "--version").splitlines() if "release" in ln.lower()]
                if nvcc_ver:
                    extra_provenance.append(f"NVCC: {nvcc_ver[-1].strip()}\n")
        else:
            extra_provenance.append("CUDA kernels: none (CPU-only build)\n")
        env = dict(os.environ)
        env.update(
            {
                "BLOOD": str(blood_bin),
                "BLOOD_NO_VERDICT_CACHE": "1",
                "GIT_DIR": git_dir,
                "TRANSCRIBE_INCLUDE": str(scratch / "include"),
                "TRANSCRIBE_OFFLINE": "1",
            }
        )
        if os.environ.get("BLOOD_CPU"):
            env["BLOOD_CPU"] = os.environ["BLOOD_CPU"]
        cli_cmd = [str(blood_bin), "--frozen", "build", "asr.main", "--release", "--offline", "-o"]
        lib_cmd = [sys.executable, "-B", "abi/build.py"]
        clang_cmd = os.environ.get("CC", "clang")
        try:
            ldd_first = output("ldd", "--version").splitlines()[0]
            extra_provenance.append(f"libc: {ldd_first}\n")
        except (OSError, subprocess.CalledProcessError):
            pass
    else:
        env = dict(os.environ)
        env.update(
            {
                "BLOOD": str(blood_bin),
                "BLOOD_NO_VERDICT_CACHE": "1",
                "GIT_DIR": git_dir,
                "TRANSCRIBE_INCLUDE": str(scratch / "include"),
                "TRANSCRIBE_OFFLINE": "1",
            }
        )
        if os.environ.get("BLOOD_CPU"):
            env["BLOOD_CPU"] = os.environ["BLOOD_CPU"]
        cli_cmd = [str(blood_bin), "--frozen", "build", "asr.main", "--release", "--offline", "-o"]
        lib_cmd = [sys.executable, "-B", "abi/build.py"]
        clang_cmd = os.environ.get("CC", "clang")

    rebuild_dir = scratch / "rebuild"
    rebuild_dir.mkdir()
    rebuilt_cli = rebuild_dir / spec["cli_bin"]
    rebuilt_lib = rebuild_dir / spec["lib_name"]
    subprocess.run([*cli_cmd, str(rebuilt_cli)], cwd=source, env=env, check=True)
    require(rebuilt_cli.read_bytes() == files[cli_rel], f"{cli_rel} differs from the clean build at {revision}")

    subprocess.run([*lib_cmd, str(rebuilt_lib)], cwd=source, env=env, check=True)
    require(rebuilt_lib.read_bytes() == files[lib_rel], f"{lib_rel} differs from the clean build at {revision}")
    for extra in spec["extra_libs"]:
        if extra.endswith(".dll"):
            rebuilt_extra = rebuild_dir / extra
            require(
                rebuilt_extra.is_file() and rebuilt_extra.read_bytes() == files[f"lib/{extra}"],
                f"lib/{extra} differs from the clean build at {revision}",
            )

    require(output("git", "-C", ROOT, "rev-parse", "HEAD") == revision, "HEAD changed during the build")
    return (
        f"Engine source: {revision}\n"
        "CLI and shared library matched an offline rebuild byte for byte.\n"
        f"Compiler: {output(str(blood_bin), '--version', env=env)}\n"
        f"Clang: {output(clang_cmd, '--version', env=env).splitlines()[0]}\n"
        + "".join(extra_provenance)
    )


def payload(target_name, products, verify_in=None):
    spec = TARGETS[target_name]
    cli_name = spec["cli_bin"]
    lib_name = spec["lib_name"]
    files = {
        f"bin/{cli_name}": (products / cli_name).read_bytes(),
        f"lib/{lib_name}": (products / lib_name).read_bytes(),
        "INSTALL.md": (HERE / "INSTALL.md").read_bytes(),
        "LICENSE": (ROOT / "LICENSE").read_bytes(),
        "licenses/THIRD_PARTY.md": (ROOT / "THIRD_PARTY.md").read_bytes(),
        "provenance/package.lock": (ROOT / "package.lock").read_bytes(),
    }
    for extra in spec["extra_libs"]:
        extra_path = products / extra
        require(extra_path.is_file(), f"Missing required library artifact: {extra_path}")
        files[f"lib/{extra}"] = extra_path.read_bytes()

    # Use only pinned public headers and notices from upstream.
    archive = subprocess.check_output(
        ["git", "-C", UPSTREAM, "archive", "--format=tar", REVISION, "include", *NOTICES]
    )
    with tarfile.open(fileobj=io.BytesIO(archive)) as upstream:
        for entry in upstream:
            if entry.isfile():
                name = NOTICES.get(entry.name, entry.name)
                files[name] = upstream.extractfile(entry).read()

    toolchain_match = re.search(r'toolchain:\s*"([0-9.]+)"', (ROOT / "workspace.blood").read_text(encoding="utf-8"))
    require(toolchain_match, "Missing Blood toolchain version in workspace.blood")
    version = toolchain_match[1]
    blood = find_blood_toolchain(version)
    for name in ("LICENSE", "THIRD-PARTY-NOTICES.md", "UNICODE-LICENSE.txt"):
        files[f"licenses/blood/{name}"] = read_blood_license(blood, name)

    source = (
        verify_source(target_name, files, blood, verify_in)
        if verify_in
        else "SHA256SUMS identifies the supplied binaries. Their source revision is unverified.\n"
    )
    files["provenance/inputs.txt"] = (
        f"transcribe.blood local prebuilt candidate, {spec['target_desc']}\n"
        f"{source}"
        f"Workspace toolchain: Blood {version} (see package.lock for dependencies)\n"
        f"Public headers: handy-computer/transcribe.cpp v0.6.0 at {REVISION}\n"
        f"Header ABI: {files['include/transcribe.abihash'].decode().strip()}\n"
        f"{spec['linkage_note']}"
    ).encode()
    aliases = {f"lib/{name}": files[f"lib/{lib_name}"] for name in spec["aliases"]}
    files["SHA256SUMS"] = checksums(files | aliases)
    return files


def write_tar_gz(path, root, files, aliases=(), lib_name="libtranscribe.dylib"):
    # Construct entries from bytes to exclude host paths, timestamps, xattrs and user IDs.
    with (
        path.open("xb") as out,
        gzip.GzipFile(filename="", fileobj=out, mode="wb", mtime=0, compresslevel=9) as stream,
        tarfile.open(fileobj=stream, mode="w", format=tarfile.USTAR_FORMAT) as tar,
    ):
        for name, data in sorted(files.items()):
            entry = tarfile.TarInfo(f"{root}/{name}")
            entry.size = len(data)
            entry.mode = 0o755 if name.startswith(("bin/", "lib/")) else 0o644
            tar.addfile(entry, io.BytesIO(data))
        for alias in aliases:
            entry = tarfile.TarInfo(f"{root}/lib/{alias}")
            entry.type, entry.linkname, entry.mode = tarfile.SYMTYPE, lib_name, 0o777
            tar.addfile(entry)


def write_zip(path, root, files):
    # Deterministic zip: fixed DOS epoch timestamp, sorted entries, normalized permissions.
    with zipfile.ZipFile(path, mode="x", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for name, data in sorted(files.items()):
            info = zipfile.ZipInfo(f"{root}/{name}", date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 3  # Unix attributes for consistent cross-platform metadata
            mode = 0o755 if name.startswith(("bin/", "lib/")) else 0o644
            info.external_attr = (mode & 0xFFFF) << 16
            zf.writestr(info, data)


def write_archive(path, root, files, aliases=(), lib_name="libtranscribe.dylib"):
    path = Path(path)
    if path.suffix == ".zip":
        require(not aliases, "ZIP archives do not support POSIX symlinks")
        write_zip(path, root, files)
    else:
        write_tar_gz(path, root, files, aliases, lib_name=lib_name)


def changelog(tag, downloads, notarized=False):
    repo = os.environ.get("GITHUB_REPOSITORY", "chocochu/transcribe.blood")
    url = f"{os.environ.get('GITHUB_SERVER_URL', 'https://github.com')}/{repo}"
    # Release pages resolve relative links differently from the repository.
    notes = (ROOT / "RELEASE_NOTES.md").read_text(encoding="utf-8").strip()
    notes = re.sub(r"\]\((?![a-zA-Z][\w+.-]*:|/|#)", f"]({url}/blob/{tag}/", notes)

    # Include direct commits and squash merges, even in repositories with no PRs.
    tags = output("git", "-C", ROOT, "tag", "--merged", "HEAD", "--no-contains", "HEAD", "--sort=-v:refname")
    previous = next((t for t in tags.splitlines() if RELEASE_TAG.fullmatch(t)), None)
    lines = [notes, "", "## Downloads", ""]
    if notarized:
        lines.extend(["The standalone macOS CLI is signed with Developer ID and notarized by Apple.", ""])
    for label, cli, sdk, full, lib_desc in downloads:
        lines.extend(
            [
                f"### {label}",
                "",
                f"- **CLI** · `{cli}` contains the `transcribe` command.",
                f"- **C SDK** · `{sdk}` contains {lib_desc} and the public headers.",
                f"- **Full package** · `{full}` includes both, installation instructions and build details.",
                "",
            ]
        )
    lines.extend(
        [
            "Model weights are downloaded separately. Use `SHA256SUMS` to verify all downloads.",
            "",
            f"## Changelog for {tag}",
            "",
        ]
    )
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
    return ("\n".join(lines) + "\n").encode("utf-8")


def lib_description(target_name):
    if target_name == "macos-arm64":
        return "`libtranscribe.dylib`"
    if target_name == "linux-x86_64":
        return "`libtranscribe.so`"
    return "`transcribe.dll`, `transcribe_runtime.dll`, and `transcribe.lib`"


def release_assets(target_name, directory, files, tag):
    spec = TARGETS[target_name]
    base = f"transcribe-blood-{tag[1:]}"
    notices = {name: data for name, data in files.items() if name == "LICENSE" or name.startswith("licenses/")}
    cli = directory / f"{base}-{spec['cli_suffix']}"
    sdk = directory / f"{base}-{spec['sdk_suffix']}"
    cli_rel = f"bin/{spec['cli_bin']}"
    library = {name: data for name, data in files.items() if name.startswith(("lib/", "include/", "provenance/"))}
    write_archive(cli, "transcribe-blood", notices | {cli_rel: files[cli_rel]})
    write_archive(sdk, "transcribe-blood-sdk", notices | library, spec["aliases"], lib_name=spec["lib_name"])
    full_name = spec["full_name"] + spec["ext"]
    (directory / "INSTALL.md").write_bytes(files["INSTALL.md"])
    (directory / "CHANGELOG.md").write_bytes(
        changelog(tag, [(spec["label"], cli.name, sdk.name, full_name, lib_description(target_name))])
    )
    (directory / "SHA256SUMS").write_bytes(
        checksums({p.name: p.read_bytes() for p in directory.iterdir() if p.is_file() and p.name != "SHA256SUMS"})
    )


def header_exports(include_dir):
    cc = os.environ.get("CC", "clang")
    cmd = [cc, "-std=c11", "-I", str(include_dir), "-xc", "-", "-fsyntax-only", "-Xclang", "-ast-dump=json"]
    raw = subprocess.check_output(cmd, input=b"#include <transcribe/extensions.h>\n")
    nodes = json.loads(raw)["inner"]
    functions = {
        node["name"]
        for node in nodes
        if node.get("kind") == "FunctionDecl" and node.get("name", "").startswith("transcribe_")
    }
    require(len(functions) == 171, f"Expected 171 public functions in v0.6.0 headers, found {len(functions)}")
    return functions


def inspect_macos(path):
    lib_name = TARGETS["macos-arm64"]["lib_name"]
    soname = "libtranscribe.0.6.dylib"
    require(output("lipo", "-archs", path) == "arm64", f"{path}: expected arm64 only")
    commands = output("otool", "-l", path)
    dependencies = [line.strip() for line in output("otool", "-L", path).splitlines()[1:]]
    if path.name == lib_name:
        identity = f"@rpath/{soname} (compatibility version 0.6.0, current version 0.6.0)"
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
    undefs = [line.split()[-1] for line in output("nm", "-u", path).splitlines() if line.strip()]
    bad_net = [s for s in undefs if POSIX_NET_RE.match(s) or "CFNetwork" in s or "NSURL" in s]
    require(not bad_net, f"{path}: unexpected network symbols: {bad_net}")
    subprocess.run(["codesign", "--verify", "--strict", path], check=True)


def exports_macos(path):
    return {
        s[1:] for s in output("nm", "-gUj", path).splitlines() if s.startswith("_transcribe_")
    }


def inspect_linux(path, is_lib):
    header = output("readelf", "-h", path)
    require("ELF64" in header and "Advanced Micro Devices X86-64" in header, f"{path}: expected ELF64 x86-64")
    dynamic = output("readelf", "-d", path)
    require("(RPATH)" not in dynamic and "(RUNPATH)" not in dynamic, f"{path}: unexpected RPATH/RUNPATH")
    needed = re.findall(r"\(NEEDED\)\s+Shared library:\s+\[([^\]]+)\]", dynamic)
    extra = [lib for lib in needed if lib not in LINUX_ALLOWED_LIBS]
    require(not extra, f"{path}: unexpected shared library dependencies: {extra}")
    if is_lib:
        require("(SONAME)" in dynamic and "[libtranscribe.so.0.6]" in dynamic, f"{path}: missing SONAME libtranscribe.so.0.6")
    undefs = [line.split()[-1] for line in output("nm", "-D", "-u", path).splitlines() if line.strip()]
    bad_net = [s for s in undefs if POSIX_NET_RE.match(s)]
    require(not bad_net, f"{path}: unexpected network symbols: {bad_net}")
    bad_ggml = [s for s in undefs if re.match(r"^gg(ml|uf)_", s)]
    require(not bad_ggml, f"{path}: unexpected ggml/gguf symbols: {bad_ggml}")


def exports_linux(path):
    defined = output("nm", "-D", "--defined-only", path).splitlines()
    syms, leaked = set(), []
    for line in defined:
        parts = line.split()
        if len(parts) >= 3 and parts[1] == "T":
            sym = parts[2].split("@")[0]
            if sym.startswith("transcribe_"):
                syms.add(sym)
            elif sym.startswith(("tb_", "blood_", "ggml_", "gguf_")):
                leaked.append(sym)
    require(not leaked, f"{path}: leaked internal symbols: {leaked}")
    return syms


def coff_imports(path):
    raw = output("llvm-readobj", "--coff-imports", str(path))
    imports = {}
    cur = None
    for line in raw.splitlines():
        m = re.match(r"^\s*Name:\s+(\S+)", line)
        if m:
            cur = m.group(1).lower()
            imports.setdefault(cur, [])
            continue
        m = re.match(r"^\s*Symbol:\s+(\S+)", line)
        if m and cur is not None:
            imports[cur].append(m.group(1))
    return imports


def inspect_windows(path, allow_ws2_waker):
    imps = coff_imports(path)
    bad_dlls = sorted(WIN_BANNED_DLLS & set(imps))
    require(not bad_dlls, f"{path}: forbidden network DLL imports: {bad_dlls}")
    ggml_dlls = [dll for dll in imps if "ggml" in dll or "gguf" in dll]
    require(not ggml_dlls, f"{path}: unexpected ggml/gguf DLL imports: {ggml_dlls}")
    ws2 = imps.get("ws2_32.dll", [])
    if not allow_ws2_waker:
        require(not ws2, f"{path}: unexpected ws2_32.dll imports: {ws2}")
    elif ws2:
        dns_hits = [s for s in ws2 if s.lower() in WIN_BANNED_DNS]
        require(not dns_hits, f"{path}: forbidden DNS imports in ws2_32.dll: {dns_hits}")


def exports_windows(path):
    raw = output("llvm-readobj", "--coff-exports", str(path))
    exports = re.findall(r"^\s*Name:\s+(\S+)", raw, re.M)
    extra = [s for s in exports if not s.startswith("transcribe_")]
    require(not extra, f"{path}: unexpected non-transcribe exports: {extra}")
    return set(exports)


def unpack_archive(archive_path, destination):
    if archive_path.suffix == ".zip":
        with zipfile.ZipFile(archive_path, "r") as zf:
            zf.extractall(destination)
    else:
        subprocess.run(["tar", "-xzf", str(archive_path)], cwd=destination, check=True)


def rehearse(target_name, directory, temp):
    spec = TARGETS[target_name]
    archive_name = spec["full_name"] + spec["ext"]
    verify_checksum_file(directory / (archive_name + ".sha256"), directory)
    unpack_archive(directory / archive_name, temp)
    package = temp / spec["full_name"]
    verify_checksum_file(package / "SHA256SUMS", package)

    library = package / "lib" / spec["lib_name"]
    cli = package / "bin" / spec["cli_bin"]
    for alias in spec["aliases"]:
        require((library.parent / alias).readlink() == Path(spec["lib_name"]), f"Wrong alias {alias}")

    expected = header_exports(package / "include")

    if target_name == "macos-arm64":
        inspect_macos(cli)
        inspect_macos(library)
        actual = exports_macos(library)
        require(
            expected == actual,
            f"v0.6.0 exports differ: expected {len(expected)}, mismatch {sorted(expected ^ actual)}",
        )
        if STOCK.is_file():
            stock_exports = exports_macos(STOCK)
            require(
                stock_exports == actual,
                f"Stock v0.6.0 exports differ: mismatch {sorted(stock_exports ^ actual)}",
            )

        home = temp / "empty"
        home.mkdir()
        clean = {"cwd": home, "env": {"HOME": str(home), "TMPDIR": f"{home}/", "PATH": "/usr/bin:/bin"}}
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
        if STOCK.is_file():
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
            subprocess.run([client, STOCK], check=True, **clean)
            relocated = package / "bin/client"
            shutil.copy(client, relocated)
            subprocess.run([*isolated, "/bin/test", "!", "-r", HERE / "client.c"], check=True, **clean)
            subprocess.run([*isolated, relocated, library], check=True, **clean)
            require("--model" in output(*isolated, cli, "--help", **clean), "Missing CLI --model option")
            subprocess.run([client, STOCK], check=True, **clean)
        else:
            client = package / "bin/client"
            subprocess.run(
                [
                    "clang",
                    "-arch",
                    "arm64",
                    "-I",
                    package / "include",
                    HERE / "client.c",
                    library,
                    "-Wl,-rpath,@executable_path/../lib",
                    "-o",
                    client,
                ],
                check=True,
            )
            subprocess.run([*isolated, client, library], check=True, **clean)
            require("--model" in output(*isolated, cli, "--help", **clean), "Missing CLI --model option")
    elif target_name == "linux-x86_64":
        inspect_linux(cli, is_lib=False)
        inspect_linux(library, is_lib=True)
        actual = exports_linux(library)
        require(
            expected == actual,
            f"v0.6.0 exports differ: expected {len(expected)}, mismatch {sorted(expected ^ actual)}",
        )
        cc = os.environ.get("CC", "clang")
        client = package / "bin/client"
        subprocess.run(
            [
                cc,
                "-std=c11",
                "-O2",
                "-D_GNU_SOURCE",
                "-I",
                str(package / "include"),
                str(HERE / "client.c"),
                "-L",
                str(package / "lib"),
                "-ltranscribe",
                "-ldl",
                "-Wl,-rpath,$ORIGIN/../lib",
                "-o",
                str(client),
            ],
            check=True,
        )
        home = temp / "empty"
        home.mkdir()
        clean = {"cwd": home, "env": {"HOME": str(home), "TMPDIR": str(home), "PATH": "/usr/bin:/bin"}}
        subprocess.run([str(client), str(library)], check=True, **clean)
        require("--model" in output(str(cli), "--help", **clean), "Missing CLI --model option")
    else:
        runtime_dll = package / "lib/transcribe_runtime.dll"
        import_lib = package / "lib/transcribe.lib"
        require(runtime_dll.is_file() and import_lib.is_file(), "Missing Windows runtime DLL or import library")
        inspect_windows(library, allow_ws2_waker=False)
        inspect_windows(runtime_dll, allow_ws2_waker=True)
        inspect_windows(cli, allow_ws2_waker=True)
        actual = exports_windows(library)
        require(
            expected == actual,
            f"v0.6.0 exports differ: expected {len(expected)}, mismatch {sorted(expected ^ actual)}",
        )
        cc = os.environ.get("CC", "clang")
        client = package / "lib/client.exe"
        subprocess.run(
            [
                cc,
                "-std=c11",
                "-O2",
                "-I",
                str(package / "include"),
                str(HERE / "client.c"),
                str(import_lib),
                "-o",
                str(client),
            ],
            check=True,
        )
        home = temp / "empty"
        home.mkdir()
        clean_env = {
            "SYSTEMROOT": os.environ.get("SYSTEMROOT", r"C:\Windows"),
            "PATH": os.environ.get("SYSTEMROOT", r"C:\Windows") + r"\System32",
            "USERPROFILE": str(home),
            "LOCALAPPDATA": str(home / "AppData/Local"),
            "TEMP": str(home),
            "TMP": str(home),
        }
        subprocess.run([str(client), str(library)], cwd=home, env=clean_env, check=True)
        require("--model" in output(str(cli), "--help", cwd=home, env=clean_env), "Missing CLI --model option")


def assemble_release(tag, directory, notarized=False):
    """Merge multi-platform archives in directory into unified CHANGELOG.md, INSTALL.md, and SHA256SUMS."""
    require(RELEASE_TAG.fullmatch(tag), f"Expected a vMAJOR.MINOR.PATCH release tag, got {tag!r}")
    ver = tag[1:]
    base = f"transcribe-blood-{ver}"
    downloads = []
    expected = {"CHANGELOG.md", "INSTALL.md", "SHA256SUMS"}
    for target_name, spec in TARGETS.items():
        full_name = spec["full_name"] + spec["ext"]
        full_path = directory / full_name
        cli_name = f"{base}-{spec['cli_suffix']}"
        sdk_name = f"{base}-{spec['sdk_suffix']}"
        sha_path = directory / (full_name + ".sha256")
        if not any(p.exists() for p in (full_path, sha_path, directory / cli_name, directory / sdk_name)):
            continue
        require(full_path.is_file(), f"Missing {full_name} in {directory}")
        require((directory / cli_name).is_file(), f"Missing {cli_name} in {directory}")
        require((directory / sdk_name).is_file(), f"Missing {sdk_name} in {directory}")
        require(sha_path.is_file(), f"Missing {sha_path.name} in {directory}")
        require(set(parse_checksum_file(sha_path)) == {full_name}, f"Wrong archive in {sha_path.name}")
        verify_checksum_file(sha_path, directory)
        expected.update((full_name, cli_name, sdk_name, sha_path.name))
        downloads.append((spec["label"], cli_name, sdk_name, full_name, lib_description(target_name)))
    require(downloads, f"No packaged platform archives found in {directory}")
    extra = {p.name for p in directory.iterdir()} - expected
    require(not extra, f"Unexpected release files: {', '.join(sorted(extra))}")
    (directory / "INSTALL.md").write_bytes((HERE / "INSTALL.md").read_bytes())
    (directory / "CHANGELOG.md").write_bytes(changelog(tag, downloads, notarized))
    files = {p.name: p.read_bytes() for p in directory.iterdir() if p.is_file() and p.name != "SHA256SUMS"}
    (directory / "SHA256SUMS").write_bytes(checksums(files))
    verify_checksum_file(directory / "SHA256SUMS", directory)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--target",
        choices=sorted(TARGETS),
        default=None,
        help="target platform (default: auto-detected from host)",
    )
    parser.add_argument(
        "--verify-source", action="store_true", help="rebuild HEAD offline and require identical binaries"
    )
    parser.add_argument("--release-tag", help="verify source and also package the CLI and SDK for vMAJOR.MINOR.PATCH")
    parser.add_argument("--notarized", action="store_true", help="mark the signed macOS CLI in the assembled changelog")
    parser.add_argument(
        "--assemble-release",
        metavar="TAG",
        help="merge one or more platform dist folders in DESTINATION into unified CHANGELOG.md and SHA256SUMS",
    )
    parser.add_argument("products", type=Path, nargs="?", help="directory with built CLI and shared library")
    parser.add_argument("destination", type=Path, nargs="?", help="output directory")
    args = parser.parse_args()

    if args.assemble_release:
        dist = args.products or args.destination
        if dist is None:
            parser.error("--assemble-release requires a dist directory")
        assemble_release(args.assemble_release, dist.resolve(), args.notarized)
        print(dist.resolve() / "SHA256SUMS")
        return

    if args.products is None or args.destination is None:
        parser.error("products and destination directories are required")
    target_name = args.target or detect_target()
    spec = TARGETS[target_name]
    if args.release_tag is not None:
        if not RELEASE_TAG.fullmatch(args.release_tag):
            parser.error("expected a vMAJOR.MINOR.PATCH release tag")
        args.verify_source = True
    destination = args.destination.absolute()
    require(not destination.exists(), f"{destination} already exists")
    destination.parent.mkdir(parents=True, exist_ok=True)
    archive_name = spec["full_name"] + spec["ext"]
    with tempfile.TemporaryDirectory(prefix="transcribe rehearsal ", dir=destination.parent) as scratch:
        temp = Path(scratch).resolve()
        files = payload(target_name, args.products, temp if args.verify_source else None)
        dist = temp / "dist"
        dist.mkdir()
        write_archive(dist / archive_name, spec["full_name"], files, spec["aliases"], lib_name=spec["lib_name"])
        (dist / (archive_name + ".sha256")).write_bytes(
            checksums({archive_name: (dist / archive_name).read_bytes()})
        )
        rehearse(target_name, dist, temp)
        if args.release_tag:
            release_assets(target_name, dist, files, args.release_tag)
        dist.rename(destination)
    print(destination / archive_name)


if __name__ == "__main__":
    try:
        main()
    except (OSError, subprocess.CalledProcessError) as error:
        raise SystemExit(str(error))
