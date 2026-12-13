#!/usr/bin/env python3
"""Self-check for how install.py treats files that already exist in the target. Run: python3 scripts/test_install.py"""
import json, pathlib, subprocess, sys, tempfile

HERE = pathlib.Path(__file__).resolve().parent
tmp = pathlib.Path(tempfile.mkdtemp(prefix="ui-pack-install-test-"))
pack, target = tmp / "pack", tmp / "target"

PACK_CSS = '@import "tailwindcss";\n:root {\n  --accent: #1f65ed;\n  --paper: #f3f3f5;\n}\n@keyframes reveal { from { opacity: 0 } }\n'
files = {
    "tokens/globals.css": PACK_CSS,
    "tokens/layout.example.tsx": "export default function L() { return null }\n",
    "components/AppShell.tsx": "export function AppShell() { return 'pack' }\n",
    "components/Same.tsx": "export const same = 1\n",
    "components/New.tsx": "export const fresh = 1\n",
    "lib/ui-pack-config.ts": 'export const config = { productName: "my-app" }\n',
}
for rel, text in files.items():
    (pack / rel).parent.mkdir(parents=True, exist_ok=True)
    (pack / rel).write_text(text)
(pack / "pack.json").write_text(json.dumps({
    "name": "testpack", "version": "1.0.0", "requires": {}, "config": "{src}/lib/ui-pack-config.ts",
    "install": [
        {"from": "tokens/globals.css", "to": "{src}/app/globals.css", "mode": "replace-or-merge"},
        {"from": "tokens/layout.example.tsx", "to": "{src}/app/layout.tsx", "mode": "merge"},
        {"from": "components/", "to": "{src}/components/", "mode": "copy"},
        {"from": "lib/", "to": "{src}/lib/", "mode": "copy"},
    ]}))

TARGET_CSS = '@import "tailwindcss";\n:root {\n  --accent: #ece9e1;\n  --card: #fff;\n}\n@keyframes reveal { from { opacity: .5 } }\n'
own = {
    "package.json": "{}\n",
    "src/app/globals.css": TARGET_CSS,
    "src/app/layout.tsx": "export default function Mine() { return null }\n",
    "src/components/AppShell.tsx": "export function AppShell({ sidebar }) { return sidebar }\n",
    "src/components/Same.tsx": files["components/Same.tsx"],
}
for rel, text in own.items():
    (target / rel).parent.mkdir(parents=True, exist_ok=True)
    (target / rel).write_text(text)


def install(*extra):
    r = subprocess.run([sys.executable, str(HERE / "install.py"), str(pack), str(target), "--name", "demo", *extra],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    return r.stdout


def snapshot():
    return {str(p.relative_to(target)): p.read_bytes() for p in sorted(target.rglob("*")) if p.is_file()}


# dry-run writes nothing, and already says which files would be left untouched
before = snapshot()
out = install("--dry-run")
assert snapshot() == before, "dry-run changed files"
assert "would be left untouched" in out and "src/app/globals.css" in out, out

# first install: the target's own files stay byte for byte, the pack's versions sit next to them
out = install()
for rel in ("src/app/globals.css", "src/app/layout.tsx", "src/components/AppShell.tsx"):
    assert (target / rel).read_text() == own[rel], f"{rel} was overwritten"
    assert (target / (rel + ".pack-example")).exists(), f"{rel}.pack-example missing"
assert (target / "src/app/globals.css.pack-example").read_text() == PACK_CSS
assert not list(target.rglob("*.before-pack")), "no .before-pack without --overwrite"
assert "--accent" in out and "@keyframes reveal" in out and "--paper" not in out.split("defined in both")[1].split("\n")[0], out
assert "now get the target's file" in out, out
assert (target / "src/components/New.tsx").read_text() == files["components/New.tsx"]  # a new file is copied
assert '"demo"' in (target / "src/lib/ui-pack-config.ts").read_text()  # product name set on the pack's own config
lock = json.loads((target / "ui-pack.lock.json").read_text())["files"]
assert lock["src/app/globals.css"] == lock["src/components/AppShell.tsx"] == lock["src/app/layout.tsx"] == "merged", lock
assert len(lock["src/components/Same.tsx"]) == 64  # identical content is recorded as installed

# second install: nothing changes, nothing is reported as edited
for p in target.rglob("*.pack-example"):
    p.unlink()  # the merge is done
before = snapshot()
out = install()
assert snapshot() == before, "second install changed files"
assert "edited after the install" not in out and "left untouched" not in out, out

# a held-back config is not edited by --name
(target / "src/lib/ui-pack-config.ts").unlink()
lock_path = target / "ui-pack.lock.json"
(target / "src/lib/ui-pack-config.ts").write_text('export const config = { productName: "my-app", mine: true }\n')
data = json.loads(lock_path.read_text()); del data["files"]["src/lib/ui-pack-config.ts"]; lock_path.write_text(json.dumps(data))
install()
assert "mine: true" in (target / "src/lib/ui-pack-config.ts").read_text() and '"my-app"' in (target / "src/lib/ui-pack-config.ts").read_text()

# --overwrite brings the old behavior back for files the pack has not handed over yet
data = json.loads(lock_path.read_text()); del data["files"]["src/components/AppShell.tsx"]; lock_path.write_text(json.dumps(data))
install("--overwrite")
assert (target / "src/components/AppShell.tsx").read_text() == files["components/AppShell.tsx"]
assert (target / "src/components/AppShell.tsx.before-pack").read_text() == own["src/components/AppShell.tsx"]

print("test_install: ok")
