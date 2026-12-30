#!/usr/bin/env python3
"""Build the v0.6.0 transcribe C ABI shared library on macOS, Linux, and Windows.

macOS and Linux default to linking Blood's --emit staticlib into one self-contained
shared library. Windows defaults to --emit cdylib (producing transcribe_runtime.dll
beside transcribe.dll) because Blood 0.0.28 supports cdylib rather than staticlib
on x86_64-pc-windows-msvc. Pass --runtime cdylib on macOS or Linux to exercise the
same two-library architecture locally.
"""

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
C_FILES = [
    "abi/device.c",
    "abi/model.c",
    "abi/results.c",
    "abi/roles.c",
    "abi/session.c",
    "abi/stream.c",
    "abi/types.c",
    "abi/vad.c",
]


def detect_os(target):
    if target:
        low = target.lower()
        if "apple" in low or "darwin" in low:
            return "darwin"
        if "windows" in low:
            return "windows"
        if "linux" in low:
            return "linux"
        raise SystemExit(f"unsupported target triple: {target}")
    if sys.platform == "darwin":
        return "darwin"
    if sys.platform == "win32":
        return "windows"
    if sys.platform.startswith("linux"):
        return "linux"
    raise SystemExit(f"unsupported host platform: {sys.platform}")


def git_commit():
    try:
        out = subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, text=True, stderr=subprocess.DEVNULL
        ).strip()
        return out or "unknown"
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def run(cmd, env=None):
    subprocess.run(cmd, cwd=ROOT, env=env, check=True)


def run_device_test(exe, target_os, base_env):
    if target_os == "windows":
        cases = [
            ("lazy", None),
            ("malformed-env", "unknown,cpu"),
            ("malformed-env", "unknown"),
            ("malformed-metal", "unknown,metal"),
            ("empty-env", ""),
        ]
        for mode, val in cases:
            env = dict(base_env)
            if val is None:
                env.pop("TRANSCRIBE_BACKENDS", None)
            else:
                env["TRANSCRIBE_BACKENDS"] = val
            run([str(exe), mode], env=env)
        return

    # On POSIX, verify raw non-UTF-8 environment bytes fail closed instead of widening to ALL.
    cases = [
        ("lazy", None),
        ("malformed-env", b"\xff,cpu"),
        ("malformed-env", b"cpu,\xff"),
        ("malformed-env", b"\xff"),
        ("malformed-metal", b"\xff,metal"),
        ("empty-env", b""),
    ]
    for mode, val in cases:
        env = {os.fsencode(k): os.fsencode(v) for k, v in base_env.items()}
        if val is None:
            env.pop(b"TRANSCRIBE_BACKENDS", None)
        else:
            env[b"TRANSCRIBE_BACKENDS"] = val
        run([str(exe), mode], env=env)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", help="path to output shared library (.dylib, .so, or .dll)")
    parser.add_argument(
        "--runtime",
        choices=("auto", "staticlib", "cdylib"),
        default=os.environ.get("TRANSCRIBE_RUNTIME", "auto"),
        help="Blood runtime linkage mode (default: staticlib on POSIX, cdylib on Windows)",
    )
    parser.add_argument("--target", default=os.environ.get("TRANSCRIBE_TARGET"), help="optional Blood target triple")
    parser.add_argument(
        "--tests",
        action="store_true",
        default=os.environ.get("TRANSCRIBE_ABI_TESTS", "0") == "1",
        help="compile and run native ABI C tests",
    )
    args = parser.parse_args()

    target_os = detect_os(args.target)
    runtime = ("cdylib" if target_os == "windows" else "staticlib") if args.runtime == "auto" else args.runtime
    if target_os == "windows" and runtime == "staticlib":
        raise SystemExit("Blood 0.0.28 requires --runtime cdylib on Windows (--emit staticlib is unsupported)")

    include = Path(os.environ.get("TRANSCRIBE_INCLUDE", ".bench/cpp/source/include")).resolve()
    if not (include / "transcribe/extensions.h").is_file():
        raise SystemExit("Set TRANSCRIBE_INCLUDE to the transcribe.cpp v0.6.0 include directory.")

    output = Path(args.output).resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    commit = git_commit()
    blood = os.environ.get("BLOOD", "blood")
    cc = os.environ.get("CC", "clang")

    env = dict(os.environ)
    if target_os == "darwin":
        env.setdefault("MACOSX_DEPLOYMENT_TARGET", "15.0")

    tmp = Path(tempfile.mkdtemp(prefix=".transcribe.", dir=output.parent))
    try:
        blood_cmd = [blood, "--frozen", "build", "transcribe_ffi", "--release", "--emit", runtime]
        if args.target:
            blood_cmd.extend(["--target", args.target])

        runtime_artifact = None
        if runtime == "staticlib":
            runtime_out = tmp / "runtime.a"
            runtime_link = [str(runtime_out)]
        else:
            if target_os == "darwin":
                runtime_name = "libtranscribe_runtime.dylib"
            elif target_os == "windows":
                runtime_name = "transcribe_runtime.dll"
            else:
                runtime_name = "libtranscribe_runtime.so"
            runtime_out = tmp / runtime_name
            runtime_artifact = runtime_out

        blood_cmd.extend(["--emit-header", str(tmp / "runtime.h"), "-o", str(runtime_out)])
        run(blood_cmd, env=env)

        if runtime == "cdylib":
            if target_os == "darwin":
                run(["install_name_tool", "-id", f"@loader_path/{runtime_out.name}", str(runtime_out)], env=env)
                runtime_link = [str(runtime_out)]
            elif target_os == "windows":
                runtime_lib = runtime_out.with_suffix(".lib")
                if not runtime_lib.is_file():
                    raise SystemExit(f"missing Windows import library beside {runtime_out}")
                runtime_link = [str(runtime_lib)]
            else:
                runtime_link = [f"-L{tmp}", f"-l:{runtime_out.name}"]

        flags = [
            "-std=gnu23",
            "-O2",
            "-Wall",
            "-Wextra",
            "-Werror",
            f"-I{include}",
            f"-I{tmp}",
            f'-DTRANSCRIBE_COMMIT="{commit}"',
        ]
        if target_os == "darwin":
            flags.extend(["-fvisibility=hidden", "-Wl,-dead_strip"])
            sys_libs = ["-framework", "Metal", "-framework", "Foundation"] if runtime == "staticlib" else []
        elif target_os == "linux":
            flags.extend(["-fvisibility=hidden", "-fPIC", "-ffunction-sections", "-fdata-sections", "-Wl,--gc-sections"])
            sys_libs = ["-lpthread", "-lm", "-ldl"]
            if runtime == "cdylib":
                sys_libs.append("-Wl,-rpath,$ORIGIN")
        else:
            flags.append("-D_CRT_SECURE_NO_WARNINGS")
            sys_libs = []

        if args.tests and not args.target:
            exe_suffix = ".exe" if target_os == "windows" else ""
            test_flags = list(flags)
            if target_os == "windows":
                test_flags.extend(["-DTRANSCRIBE_STATIC", "-DTRANSCRIBE_API="])

            stream_sources = ["abi/tests/stream.c"] + [f for f in C_FILES if f != "abi/stream.c"]
            test_stream = tmp / f"test-stream{exe_suffix}"
            run([cc, *test_flags, *stream_sources, *runtime_link, *sys_libs, "-o", str(test_stream)], env=env)
            run([str(test_stream)], env=env)

            test_leases = tmp / f"test-leases{exe_suffix}"
            run([cc, *test_flags, "abi/tests/leases.c", *C_FILES, *runtime_link, *sys_libs, "-o", str(test_leases)], env=env)
            run([str(test_leases)], env=env)

            test_devices = tmp / f"test-devices{exe_suffix}"
            run([cc, *test_flags, "abi/tests/devices.c", *C_FILES, *runtime_link, *sys_libs, "-o", str(test_devices)], env=env)
            run_device_test(test_devices, target_os, env)

        staged = tmp / output.name
        implib_staged = None
        if target_os == "darwin":
            link_cmd = [
                cc,
                *flags,
                "-dynamiclib",
                *C_FILES,
                *runtime_link,
                *sys_libs,
                "-Wl,-exported_symbol,_transcribe_*",
                "-install_name",
                "@rpath/libtranscribe.0.6.dylib",
                "-compatibility_version",
                "0.6.0",
                "-current_version",
                "0.6.0",
                "-o",
                str(staged),
            ]
        elif target_os == "linux":
            version_script = tmp / "exports.map"
            version_script.write_text("{\n    global: transcribe_*;\n    local: *;\n};\n", encoding="utf-8")
            extra_ld = ["-Wl,--exclude-libs,ALL"] if runtime == "staticlib" else []
            link_cmd = [
                cc,
                *flags,
                "-shared",
                *C_FILES,
                *runtime_link,
                *extra_ld,
                f"-Wl,--version-script={version_script}",
                "-Wl,-soname,libtranscribe.so.0.6",
                *sys_libs,
                "-o",
                str(staged),
            ]
        else:
            implib_staged = tmp / f"{output.stem}.lib"
            link_cmd = [
                cc,
                *flags,
                "-shared",
                "-DTRANSCRIBE_BUILD",
                "-DTRANSCRIBE_API=__declspec(dllexport)",
                *C_FILES,
                *runtime_link,
                f"-Wl,/IMPLIB:{implib_staged}",
                "-Wl,/Brepro",
                *sys_libs,
                "-o",
                str(staged),
            ]

        run(link_cmd, env=env)

        if runtime_artifact is not None:
            shutil.move(str(runtime_artifact), str(output.parent / runtime_artifact.name))
        if implib_staged is not None and implib_staged.is_file():
            shutil.move(str(implib_staged), str(output.with_suffix(".lib")))
        shutil.move(str(staged), str(output))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as exc:
        raise SystemExit(exc.returncode) from None
