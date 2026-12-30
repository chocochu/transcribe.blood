"""Build a v0.6.0 C client and check stock, then an optional replacement in a fresh process."""

import argparse
import difflib
import json
import os
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PHASE = ROOT / ".phase0"
INCLUDE = PHASE / "upstream/include"
STOCK = PHASE / "build/src/libtranscribe.dylib"
REVISION = "fcdf11ce393741db1bf7a84c9d3b6d74c6684866"
MODELS = {"qwen": PHASE / "models/hk17.gguf", "unified": PHASE / "models/unified.gguf"}
MODELS.update({name: ROOT / f".m4/launch/models/{name}.gguf" for name in ("tdt", "whisper")})
MODELS["vad"] = PHASE / "models/vad.gguf"
CLANG = ["clang", "-std=c11", "-Wall", "-Wextra", "-Werror"]


def schema(directory):
    """Ask Clang about declarations, including the family headers. No hand-written ABI mirror."""

    def parse(*args):
        return subprocess.check_output(
            [*CLANG, "-I", INCLUDE, "-xc", "-", *args], input=b"#include <transcribe/extensions.h>\n"
        )

    nodes = json.loads(parse("-fsyntax-only", "-Xclang", "-ast-dump=json"))["inner"]
    functions, records, constants, checks = [], {}, [], []
    for node in nodes:
        kind, name = node["kind"], node.get("name", "")
        if kind == "EnumDecl":
            constants.extend(
                f["name"] for f in node.get("inner", []) if f.get("name", "").startswith("TRANSCRIBE_")
            )
        if not name.startswith("transcribe_"):
            continue
        if kind == "EnumDecl":
            checks.append(f"LAYOUT(enum {name});")
        if kind == "FunctionDecl":
            functions.append(name)
            checks.append(f"TYPE({name}, {node['type']['qualType']});")
        if kind == "TypedefDecl":
            checks.append(f"LAYOUT({name});")
            if not node["type"]["qualType"].startswith("enum "):
                checks.append(f"TYPE(({name})0, {node['type']['qualType']});")
        if kind == "RecordDecl" and node.get("completeDefinition"):
            records[name] = [f for f in node["inner"] if f["kind"] == "FieldDecl"]
    for line in parse("-E", "-dM").decode().splitlines():
        parts = line.split()
        if (
            len(parts) > 2
            and parts[1].startswith("TRANSCRIBE_")
            and "(" not in parts[1]
            and parts[1] not in ("TRANSCRIBE_API", "TRANSCRIBE_VERSION")
        ):
            constants.append(parts[1])
    fields = sum(map(len, records.values()))
    if (len(functions), len(records), fields, len(constants)) != (171, 42, 214, 154):
        raise SystemExit("unexpected public surface, check .phase0/upstream is v0.6.0")
    # These checks are compiled against the shipped header too when --include is used.
    names = [f.removeprefix("transcribe_") for f in functions]
    lines = ["#define SYMBOLS(X) " + " ".join(f"X({n})" for n in names)]
    lines.append("static struct { SYMBOLS(DECLARE) } api;")
    kinds = [c for c in constants if c.startswith("TRANSCRIBE_EXT_KIND_")]
    lines.append("static const uint32_t kinds[] = {" + ",".join(kinds) + ", 0};")
    lines.extend(["static void check_schema(void) {", *checks])
    for c in constants:
        lines.append(f"VALUE({c});")
        if c.startswith("TRANSCRIBE_ABI_"):
            suffix = c.removeprefix("TRANSCRIBE_ABI_").lower()
            lines.append(f"NATIVE({c}, struct transcribe_{suffix});")
    for name, fields in records.items():
        short = name.removeprefix("transcribe_")
        lines.append(f"{{ LAYOUT(struct {name});")
        if short == "ext":
            lines.append("struct transcribe_ext obj = {0};")
        else:
            lines.append(f"DEFAULTS({short}, {'ext.size' if short.endswith('_ext') else 'struct_size'});")
        for field in fields:
            key = field["name"]
            lines.append(f"TYPE(obj.{key}, {field['type']['qualType']});")
            if key == "ext":
                lines.extend([f"FIELD({name}, ext.size);", f"FIELD({name}, ext.kind);"])
            else:
                lines.append(f"FIELD({name}, {key});")
        lines.append("}")
    lines.append("}")
    (directory / "schema.h").write_text("\n".join(lines) + "\n")
    return set(functions)


def fixtures(directory):
    # A valid GGUF v3 with one unknown architecture must fail differently from bad bytes.
    def string(s):
        return struct.pack("<Q", len(s)) + s

    kv = string(b"general.architecture") + struct.pack("<I", 8) + string(b"outside-v0.6")
    (directory / "unknown.gguf").write_bytes((struct.pack("<4sIQQ", b"GGUF", 3, 0, 1) + kv).ljust(96, b"\0"))
    (directory / "broken.gguf").write_bytes(b"GGUF\x03")


def audio(case):
    from corpus import manifest, samples

    clips = ("cv_00357", "cv_00129") if case == "qwen" else ("1089-134686-0014", "1284-1180-0016")
    rows = manifest()
    a, b = (samples(rows[c]) for c in clips)
    return struct.pack("<ii", len(a), len(b)) + a.tobytes() + b.tobytes()


def probe(directory, library, include, functions, args, expected=None):
    print(f"Checking {library}", flush=True)
    names = subprocess.check_output(["nm", "-arch", "arm64", "-gUj", library], text=True).splitlines()
    exports = {n[1:] for n in names if n.startswith("_transcribe_")}
    if functions != exports:
        raise SystemExit(f"missing {sorted(functions - exports)}\nextra {sorted(exports - functions)}")
    install = (
        subprocess.check_output(["otool", "-arch", "arm64", "-L", library], text=True).splitlines()[1].strip()
    )
    if install != "@rpath/libtranscribe.0.6.dylib (compatibility version 0.6.0, current version 0.6.0)":
        raise SystemExit(f"unexpected dylib metadata: {install}")
    binary = directory / "probe"
    subprocess.run([*CLANG, "-I", include, "-I", directory, HERE / "abi.c", "-o", binary], check=True)
    results, failed = {}, []
    for case in ["abi", "mask", *args.models]:
        cmd = [binary, library, case]
        if case == "abi" and library == STOCK:
            cmd.append(REVISION)
        pcm = b""
        if case in MODELS:
            cmd.extend([MODELS[case], args.backend])
            if not args.metadata_only and case != "vad":
                pcm = audio(case)
        cpu = case == "mask" or (case in MODELS and args.backend != "metal")
        env = {**os.environ, "TRANSCRIBE_BACKENDS": "cpu" if cpu else "all"}
        run = subprocess.run(cmd, cwd=directory, env=env, input=pcm, stdout=subprocess.PIPE, check=False)
        if run.returncode:
            print(f"  {case} failed (exit {run.returncode})", flush=True)
            failed.append(case)
            if case == "abi":
                break
            continue
        results[case] = run.stdout.decode().splitlines()
        if expected is not None and results[case] != expected[case]:
            diff = difflib.unified_diff(
                expected[case], results[case], f"stock/{case}", f"candidate/{case}", lineterm=""
            )
            print("\n".join(diff), flush=True)
            failed.append(case)
            continue
        print(f"  {case} passed", flush=True)
    if failed:
        raise SystemExit("Failed checks: " + ", ".join(failed))
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("library", nargs="?", type=Path, help="candidate dylib (omit for stock only)")
    parser.add_argument(
        "--include", type=Path, help="candidate include directory for declaration/layout checks"
    )
    parser.add_argument(
        "--models", nargs="+", choices=MODELS, default=[], help="also run model correctness tests"
    )
    parser.add_argument(
        "--metadata-only", action="store_true", help="inspect model headers without inference"
    )
    parser.add_argument(
        "--backend", choices=["cpu", "metal"], default="metal", help="model backend (default Metal)"
    )
    parser.add_argument(
        "--snapshot", type=Path, help="save stock observations, or read them when testing a candidate"
    )
    args = parser.parse_args()
    if args.include and not args.library:
        parser.error("--include needs a candidate dylib")
    if args.metadata_only:
        # The optional Silero checkpoint is independent of the ASR model set.
        args.models = args.models or [m for m in MODELS if m != "vad"]
        args.backend = "metadata"
    elif "vad" in args.models and args.backend != "cpu":
        parser.error("run the Silero tests separately with --models vad --backend cpu")
    elif args.models:
        sys.dont_write_bytecode = True
        sys.path.insert(0, str(HERE.parent / "phase0"))
    with tempfile.TemporaryDirectory() as d:
        directory = Path(d).resolve()
        functions = schema(directory)
        fixtures(directory)
        print("v0.6.0 · 171 signatures · 154 constants · 42 structs · 214 fields · 34 runtime IDs")
        if args.library and args.snapshot:
            expected = json.loads(args.snapshot.read_text())
            for case in ("abi", "mask", *args.models):
                if case not in expected:
                    raise SystemExit(f"no stock observations for {case}")
                if case in MODELS and expected[case][:1] != ["backend " + args.backend]:
                    raise SystemExit(f"wrong backend in snapshot for {case}")
        else:
            expected = probe(directory, STOCK, INCLUDE, functions, args)
            if args.snapshot:
                args.snapshot.write_text(json.dumps(expected, indent=2, ensure_ascii=False) + "\n")
        if args.library:
            probe(directory, args.library.resolve(), args.include or INCLUDE, functions, args, expected)
            print("Candidate matches stock")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        raise SystemExit(str(exc)) from None
