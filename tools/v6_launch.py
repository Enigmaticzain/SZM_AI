#!/usr/bin/env python3
"""Bootstrap + launch the v6 training round inside a connected Colab runtime.

Assumes the MCP bridge (`tools/mcp_bridge.py serve ...`) is running, the
notebook has an attached GPU runtime, and the Colab tab has connected to the
bridge (all 8 notebook tools visible).

Reads the local rclone config from ~/.config/rclone/rclone.conf (never
prints it), embeds it in a one-off bootstrap cell that installs rclone in the
Colab VM, fetches + MD5-verifies the code tarball from Drive, and launches
training/colab_v6_long_run.py launcher detached with logs at /content/v6_run.log.

    python3 tools/v6_launch.py [--no-launch]   # --no-launch: bootstrap only
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import pathlib
import sys

TOOLS_DIR = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS_DIR))
from colab_exec import call, unwrap  # noqa: E402

TARBALL = "szm-drive:SZM/AI/Checkpoints/szm_ai_v6_code_r2.tar.gz"
EXPECTED_MD5 = "05197b16d840a4884a3d00fd9dcf558e"
RCLONE_CONF = pathlib.Path.home() / ".config/rclone/rclone.conf"

BOOT_TEMPLATE = r'''
import os, sys, base64, pathlib, subprocess, shutil, hashlib, zipfile, urllib.request, time
t0=time.time()
print('BOOT_START', os.uname().nodename)
UA='Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36'
if not shutil.which('rclone'):
    url='https://downloads.rclone.org/rclone-current-linux-amd64.zip'
    req=urllib.request.Request(url, headers={'User-Agent': UA})
    with urllib.request.urlopen(req, timeout=120) as r, open('/tmp/rclone.zip','wb') as f:
        shutil.copyfileobj(r, f)
    with zipfile.ZipFile('/tmp/rclone.zip') as z:
        name=[n for n in z.namelist() if n.endswith('/rclone')][0]
        z.extract(name, '/tmp/rclone_x')
    src=os.path.join('/tmp/rclone_x', name)
    shutil.copy(src, '/usr/local/bin/rclone'); os.chmod('/usr/local/bin/rclone', 0o755)
print('rclone', subprocess.run(['rclone','version'],capture_output=True,text=True).stdout.splitlines()[0])
cfg_path = pathlib.Path('/root/.config/rclone/rclone.conf')
cfg_path.parent.mkdir(parents=True, exist_ok=True)
cfg_path.write_bytes(base64.b64decode('__B64__')); os.chmod(cfg_path, 0o600)
ls = subprocess.run(['rclone','lsf','szm-drive:SZM/AI/Checkpoints/'],capture_output=True,text=True)
print('drive reachable rc', ls.returncode, 'entries', len(ls.stdout.split()))
if ls.returncode != 0:
    print('drive err', ls.stderr[-300:]); raise SystemExit(1)
boot_dir = pathlib.Path('/content/boot'); boot_dir.mkdir(exist_ok=True)
subprocess.run(['rclone','copyto','__TARBALL__', str(boot_dir/'code.tar.gz')], check=True)
md5 = hashlib.md5((boot_dir/'code.tar.gz').read_bytes()).hexdigest()
print('tarball md5', md5, 'ok', md5 == '__MD5__')
if md5 != '__MD5__': raise SystemExit('md5 mismatch')
import tarfile
with tarfile.open(boot_dir/'code.tar.gz') as t:
    t.extractall(boot_dir, filter='data')
if __LAUNCH__:
    log_path = '/content/v6_run.log'
    log = open(log_path, 'w')
    p = subprocess.Popen(
        [sys.executable, '-u', str(boot_dir/'training/colab_v6_long_run.py')],
        stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
        start_new_session=True, cwd='/content',
    )
    print('LAUNCH_PID', p.pid, 'setup_seconds', round(time.time()-t0,1))
    diag_path = pathlib.Path('/content/colab_diag.py')
    diag_path.write_text(__DIAG__)
    subprocess.Popen(
        [sys.executable, str(diag_path)],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        start_new_session=True, cwd='/content',
    )
    time.sleep(8)
    print('launcher_alive', p.poll() is None)
    print((pathlib.Path(log_path).read_text(errors='ignore')[-1200:]))
else:
    print('BOOTSTRAP_ONLY done', round(time.time()-t0,1))
'''


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-launch", action="store_true")
    args = ap.parse_args()

    b64 = base64.b64encode(RCLONE_CONF.read_bytes()).decode()
    diag_src = (TOOLS_DIR / "colab_diag.py").read_text(encoding="utf-8")
    code = (BOOT_TEMPLATE.replace("__B64__", b64)
                        .replace("__TARBALL__", TARBALL)
                        .replace("__MD5__", EXPECTED_MD5)
                        .replace("__LAUNCH__", "False" if args.no_launch else "True")
                        .replace("__DIAG__", repr(diag_src)))
    added = unwrap(call("add_code_cell", {"cellIndex": 0, "language": "python",
                                          "code": code}, 120))
    cid = added.get("newCellId") or added.get("cellId")
    print("bootstrap cell", cid)
    if not cid:
        print(added)
        return 2
    out = unwrap(call("run_code_cell", {"cellId": cid}, 300))
    for item in out.get("outputs") or []:
        txt = item.get("text") if isinstance(item, dict) else None
        if isinstance(txt, list):
            txt = "".join(txt)
        if txt:
            print(txt, end="")
        if isinstance(item, dict) and item.get("ename"):
            print(item.get("ename"), item.get("evalue"))
    print("__CELL__", cid)
    return 0


if __name__ == "__main__":
    sys.exit(main())
