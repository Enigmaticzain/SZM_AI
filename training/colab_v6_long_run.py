#!/usr/bin/env python3
"""Colab launcher for the 4-hour v6 self-learning round.

Run inside ONE Colab cell after rclone is installed and configured:

    nohup python3 -u /content/szm_ai_training_v6/colab_v6_long_run.py \
        > /content/v6_run.log 2>&1 &

Why this exists (lessons from the lost hour):
- Every Colab runtime reset wipes /content, so setup (model download, unsloth,
  seeds, rclone) is re-done every launch.  This script aborts immediately if
  there is no CUDA GPU instead of failing 10 minutes in.
- Training saves + uploads a checkpoint every SAVE_STEPS steps and writes a
  progress log to Drive every SYNC_SECONDS.  Monitoring happens from local
  rclone against Drive, never by touching the Colab kernel.
- If the runtime resets mid-run, re-running this script detects the uploaded
  adapter/checkpoint on Drive and resumes exactly where it stopped.
"""

from __future__ import annotations

import json
import os
import pathlib
import shutil
import subprocess
import sys
import tarfile
import threading
import time
from datetime import datetime

WORK_DIR = pathlib.Path("/content/szm_ai_training_v6")
CODE_TARBALL = "szm-drive:SZM/AI/Checkpoints/szm_ai_v6_code_r2.tar.gz"
MODEL_DIR = pathlib.Path("/content/model_dl/kimi_distilled_9b")
MODEL_REPO = "khazarai/Qwen3.5-9B-Kimi-k3-Distilled"
MODEL_CACHE = "szm-drive:SZM/AI/Models/qwen3.5-9b-kimi-distilled"
# Exact manifest (name, bytes) of the base model.  A model directory is only
# usable when every shard and the tokenizer are present with exact sizes: a
# partial Drive cache with just config.json must never count as "ready".
MODEL_FILES = (
    ("model.safetensors.index.json", 79657),
    ("tokenizer_config.json", 15428),
    ("chat_template.jinja", 7992),
    ("README.md", 4137),
    ("config.json", 3289),
    (".gitattributes", 1570),
    ("processor_config.json", 1296),
    ("generation_config.json", 163),
    ("model.safetensors-00001-of-00004.safetensors", 5276436216),
    ("model.safetensors-00002-of-00004.safetensors", 5335161512),
    ("model.safetensors-00003-of-00004.safetensors", 5368717440),
    ("model.safetensors-00004-of-00004.safetensors", 3325995712),
    ("tokenizer.json", 19989343),
)
V5_ADAPTER = "szm-drive:SZM/AI/Adapters/selflearn-v5_20261218"
V6_ADAPTER = "szm-drive:SZM/AI/Adapters/selflearn-v6_20261218"
RUN_DEST = "szm-drive:SZM/AI/Runs/v6_20261218"
LOG_PATH = pathlib.Path("/content/v6_run.log")

SAVE_STEPS = 5
SAVE_TOTAL_LIMIT = 8
MAX_STEPS = 2700
SYNC_SECONDS = 20

# Files a checkpoint directory must contain (non-empty) before resume trusts
# it.  Uploads happen asynchronously now, so a partial checkpoint can exist on
# Drive if the runtime is reclaimed mid-upload.
RESUME_REQUIRED = (
    "adapter_config.json",
    "adapter_model.safetensors",
    "trainer_state.json",
    "optimizer.pt",
)


def checkpoint_complete(ckpt_dir: pathlib.Path) -> bool:
    for name in RESUME_REQUIRED:
        try:
            if (ckpt_dir / name).stat().st_size <= 0:
                return False
        except OSError:
            return False
    return True


def model_ready(model_dir: pathlib.Path = MODEL_DIR) -> bool:
    """True only when every manifest file exists with its exact byte size."""
    for name, size in MODEL_FILES:
        path = model_dir / name
        try:
            if path.stat().st_size != size:
                return False
        except OSError:
            return False
    return True


def _downloaded_bytes(model_dir: pathlib.Path, fname: str) -> int:
    """Bytes on disk for a file, including huggingface_hub .incomplete parts."""
    best = 0
    target = model_dir / fname
    try:
        if target.exists():
            best = max(best, target.stat().st_size)
    except OSError:
        pass
    # huggingface_hub >= 2 stores local_dir partial downloads as
    # .cache/huggingface/download/.../<hash>.<etag>.incomplete (the original
    # filename is not in the partial file's name), so sum every incomplete part.
    cache = model_dir / ".cache" / "huggingface" / "download"
    try:
        if cache.exists():
            for part in cache.rglob("*.incomplete"):
                if part.is_file():
                    best += part.stat().st_size
    except OSError:
        pass
    return best


# 0 = unlimited.  Throttling at 35 MB/s did not prevent resets (sessions were
# reset after ~70 s regardless), so maximize throughput and parallelize shards.
MAX_DL_MBPS = float(os.environ.get("SZM_DL_MBPS", "0") or 0)


def _part_path(fname: str) -> pathlib.Path:
    return MODEL_DIR / (fname + ".szmpart")


def hf_download_file(fname: str, size: int, max_attempts: int = 4) -> bool:
    """Resumable streaming download of one repo file.

    Logs progress every 10 s, fsyncs periodically to bound dirty page cache,
    and resumes with an HTTP Range request if the connection drops.  Optional
    rate cap via SZM_DL_MBPS (default unlimited).
    """
    import urllib.parse
    import urllib.request

    target = MODEL_DIR / fname
    part = _part_path(fname)
    if target.exists() and target.stat().st_size == size:
        return True
    url = f"https://huggingface.co/{MODEL_REPO}/resolve/main/{urllib.parse.quote(fname)}"
    limit = MAX_DL_MBPS * 1e6 if MAX_DL_MBPS > 0 else 0.0
    for attempt in range(1, max_attempts + 1):
        have = part.stat().st_size if part.exists() else 0
        if have > size:
            part.unlink()
            have = 0
        if have == size:
            part.replace(target)
            return True
        req = urllib.request.Request(url, headers={"User-Agent": "szm-v6-downloader/1.0"})
        if have:
            req.add_header("Range", f"bytes={have}-")
        t0 = time.time()
        base = have
        last_log = 0.0
        since_fsync = 0
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                status = getattr(resp, "status", 200)
                if status == 200 and have:
                    log(f"hf server ignored Range for {fname}; restarting from 0")
                    have = 0
                    base = 0
                    mode = "wb"
                elif status == 206 or (status == 200 and have == 0):
                    mode = "ab" if have else "wb"
                else:
                    log(f"hf unexpected HTTP {status} for {fname}")
                    return False
                got = have
                start = time.time()
                with open(part, mode) as f:
                    while True:
                        chunk = resp.read(2 * 1024 * 1024)
                        if not chunk:
                            break
                        f.write(chunk)
                        got += len(chunk)
                        since_fsync += len(chunk)
                        if since_fsync >= 128 * 1024 * 1024:
                            f.flush()
                            os.fsync(f.fileno())
                            try:
                                os.posix_fadvise(
                                    f.fileno(), 0, 0, os.POSIX_FADV_DONTNEED
                                )
                            except (AttributeError, OSError):
                                pass
                            since_fsync = 0
                        if limit:
                            expected = (got - base) / limit
                            elapsed = time.time() - start
                            if expected > elapsed:
                                time.sleep(min(expected - elapsed, 5.0))
                        now = time.time()
                        if now - last_log >= 10:
                            last_log = now
                            rate = (got - base) / max(now - start, 0.001) / 1e6
                            log(
                                f"hf progress {fname}: {got}/{size} bytes "
                                f"({100.0 * got / size:.1f}%) {rate:.1f} MB/s"
                            )
        except Exception as exc:  # network error / timeout
            log(f"hf attempt {attempt} error for {fname}: {type(exc).__name__}: {exc}")
        if part.exists() and part.stat().st_size == size:
            part.replace(target)
            log(
                f"hf downloaded {fname} ok ({size} bytes, "
                f"{round(time.time() - t0, 1)}s)"
            )
            # Mirror the file to the Drive model cache in the background so
            # later runtimes skip the HF download once the cache is complete.
            threading.Thread(
                target=cache_upload_file,
                args=(fname, size),
                name=f"cache-upload-{fname}",
                daemon=True,
            ).start()
            return True
        have = part.stat().st_size if part.exists() else 0
        log(f"hf attempt {attempt} incomplete for {fname} at {have}/{size} bytes")
    return False


def hf_download_missing(max_workers: int = 4) -> bool:
    """Download all missing manifest files concurrently (thread-per-shard)."""
    from concurrent.futures import ThreadPoolExecutor
    import urllib.parse  # noqa: F401  (ensure import available in workers)

    missing = []
    for fname, size in MODEL_FILES:
        target = MODEL_DIR / fname
        if target.exists() and target.stat().st_size == size:
            continue
        missing.append((fname, size))
        log(f"hf queue {fname} ({size} bytes)")
    if not missing:
        return True
    ok = True
    with ThreadPoolExecutor(max_workers=min(max_workers, len(missing))) as pool:
        futures = {
            pool.submit(hf_download_file, fname, size): fname
            for fname, size in missing
        }
        for fut in futures:
            fname = futures[fut]
            try:
                result = fut.result()
            except Exception as exc:
                log(f"hf thread error for {fname}: {type(exc).__name__}: {exc}")
                result = False
            if not result:
                ok = False
    return ok


_CACHE_UPLOAD_LOCK = threading.Lock()
_CACHE_UPLOADS: set[str] = set()


def cache_upload_file(fname: str, size: int | None = None) -> None:
    """Best-effort background mirror of one model file to the Drive cache.

    ``--size-only`` makes this skip files already present on Drive with the
    right size, so repeated VM lifetimes accumulate the cache shard by shard.
    Never raises: cache population must not interfere with training.
    """
    with _CACHE_UPLOAD_LOCK:
        if fname in _CACHE_UPLOADS:
            return
        _CACHE_UPLOADS.add(fname)
    src = MODEL_DIR / fname
    rclone_bin = shutil.which("rclone") or "rclone"
    started = time.time()
    ok = False
    try:
        proc = subprocess.run(
            [
                rclone_bin, "copyto", str(src), f"{MODEL_CACHE}/{fname}",
                "--size-only", "--drive-chunk-size", "128M", "--retries", "1",
            ],
            capture_output=True,
            text=True,
            timeout=1800,
        )
        ok = proc.returncode == 0
        if ok:
            log(f"cache upload ok {fname} ({round(time.time() - started, 1)}s)")
        else:
            tail = ((proc.stderr or proc.stdout or "").strip())[-300:]
            log(f"cache upload failed {fname} rc={proc.returncode}: {tail}")
    except Exception as exc:  # network/disk error -> retry on a later runtime
        log(f"cache upload error {fname}: {type(exc).__name__}: {exc}")
    finally:
        if not ok:
            with _CACHE_UPLOAD_LOCK:
                _CACHE_UPLOADS.discard(fname)


def start_cache_uploads() -> None:
    """Upload every verified model file to Drive concurrently (background)."""
    for fname, size in MODEL_FILES:
        path = MODEL_DIR / fname
        try:
            if path.stat().st_size != size:
                continue
        except OSError:
            continue
        threading.Thread(
            target=cache_upload_file,
            args=(fname, size),
            name=f"cache-upload-{fname}",
            daemon=True,
        ).start()


def log(message: str) -> None:
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {message}", flush=True)


def run(cmd: list[str], *, timeout: int = 900, check: bool = False) -> subprocess.CompletedProcess:
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    if result.returncode != 0:
        log(f"cmd failed rc={result.returncode}: {' '.join(cmd[:4])} ...")
        if result.stderr:
            log(result.stderr[-1200:])
        if check:
            raise SystemExit(result.returncode)
    return result


def rclone(*args: str, timeout: int = 600, check: bool = True) -> subprocess.CompletedProcess:
    return run(["rclone", *args], timeout=timeout, check=check)


def log_sync_thread(stop: threading.Event) -> None:
    while not stop.is_set():
        try:
            subprocess.run(
                ["rclone", "copyto", str(LOG_PATH), f"{RUN_DEST}/v6_run.log"],
                capture_output=True,
                text=True,
                timeout=60,
            )
        except Exception:
            pass
        stop.wait(SYNC_SECONDS)


def main() -> None:
    log("V6_LAUNCHER_START")
    if shutil.which("rclone") is None:
        raise SystemExit("rclone missing: install + configure it before launching")

    # 1. Fail fast on missing GPU (do not burn minutes downloading a model).
    probe = run(
        [
            sys.executable,
            "-c",
            "import torch; print(torch.cuda.is_available(), torch.cuda.device_count())",
        ],
        timeout=60,
    )
    log(f"cuda probe: {probe.stdout.strip()}")
    if probe.returncode != 0 or not probe.stdout.strip().startswith("True 1"):
        raise SystemExit("NO CUDA GPU AVAILABLE - reconnect the Colab runtime and relaunch")

    stop = threading.Event()
    threading.Thread(target=log_sync_thread, args=(stop,), daemon=True).start()

    try:
        # 2. Fresh code from Drive.
        WORK_DIR.mkdir(parents=True, exist_ok=True)
        os.chdir(WORK_DIR)
        tarball = WORK_DIR / "code.tar.gz"
        rclone("copyto", CODE_TARBALL, str(tarball))
        for name in ("szm_ai", "training", "tests"):
            if (WORK_DIR / name).exists():
                shutil.rmtree(WORK_DIR / name)
        with tarfile.open(tarball, "r:gz") as tar:
            tar.extractall(WORK_DIR, filter="data")
        for entry in (WORK_DIR, WORK_DIR / "training"):
            if str(entry) not in sys.path:
                sys.path.insert(0, str(entry))
        log(f"code ready: {sorted(p.name for p in WORK_DIR.iterdir())[:12]}")

        # Start unsloth install in the background so it overlaps the model
        # download (pip is network/CPU heavy, download is network/disk).
        pip_proc: subprocess.Popen | None = None
        pip_log_path = pathlib.Path("/content/pip_unsloth.log")
        chk = subprocess.run(
            [sys.executable, "-c", "import unsloth"],
            capture_output=True, text=True, timeout=60,
        )
        if chk.returncode != 0:
            log("starting background unsloth install ...")
            pip_log_fh = open(pip_log_path, "w")
            pip_proc = subprocess.Popen(
                [
                    sys.executable, "-m", "pip", "install", "-q",
                    "unsloth[colab]@git+https://github.com/unslothai/unsloth.git",
                ],
                stdout=pip_log_fh, stderr=subprocess.STDOUT,
            )
        else:
            log("unsloth already installed")

        # 2b. Colab free-tier runtimes often live only ~2-4 minutes, so overlap
        # everything that does not need the base model (Drive prefetch of the
        # warm-start adapter + resume checkpoint, corpus ingest/replay) with the
        # model download/load instead of doing it sequentially afterwards.
        prefetch_result: dict[str, str | None] = {
            "resume_adapter_dir": None,
            "resume_checkpoint": None,
        }
        prefetch_error: list[BaseException] = []
        corpus_error: list[BaseException] = []

        def _prefetch_drive() -> None:
            try:
                start_dir = pathlib.Path("/content/start_adapter_v5")
                start_dir.mkdir(parents=True, exist_ok=True)
                for fname in ("adapter_model.safetensors", "adapter_config.json"):
                    if not (start_dir / fname).exists():
                        rclone(
                            "copyto", f"{V5_ADAPTER}/{fname}",
                            str(start_dir / fname), timeout=300, check=False,
                        )
                ckpt_root = WORK_DIR / "checkpoints"
                ckpt_root.mkdir(parents=True, exist_ok=True)
                ls_run = rclone("lsf", RUN_DEST, check=False)
                run_entries = (
                    set((ls_run.stdout or "").split())
                    if ls_run.returncode == 0 else set()
                )
                ls = rclone("lsf", f"{RUN_DEST}/adapters", check=False)
                if ls.returncode != 0 or not ls.stdout.strip():
                    return
                names = sorted(
                    n.strip("/") for n in ls.stdout.split()
                    if n.strip("/").startswith("v")
                )
                log(f"resume candidates on Drive: {names}")
                candidates: list[tuple[int, str, str]] = []
                adapter_listing: dict[str, set[str]] = {}
                for name in names:
                    listing = rclone("lsf", f"{RUN_DEST}/adapters/{name}", check=False)
                    if listing.returncode != 0:
                        continue
                    entries = listing.stdout.split()
                    adapter_listing[name] = {e.strip("/") for e in entries}
                    for entry in entries:
                        entry = entry.strip("/")
                        if entry.startswith("checkpoint-") and entry.split("-")[-1].isdigit():
                            candidates.append((int(entry.split("-")[-1]), name, entry))
                for _step, name, latest_ckpt in sorted(candidates, reverse=True):
                    remote_ckpt = f"{RUN_DEST}/adapters/{name}/{latest_ckpt}"
                    remote_ls = rclone("lsf", remote_ckpt, check=False)
                    remote_files = set((remote_ls.stdout or "").split())
                    if not all(f in remote_files for f in RESUME_REQUIRED):
                        # Do not spend time copying a checkpoint whose upload
                        # was cut short by an earlier runtime reset.
                        log(f"checkpoint {name}/{latest_ckpt} incomplete on Drive; trying older")
                        continue
                    local_adapter = ckpt_root / "adapters" / name
                    local_ckpt = local_adapter / latest_ckpt
                    if local_ckpt.exists():
                        shutil.rmtree(local_ckpt)
                    local_adapter.mkdir(parents=True, exist_ok=True)
                    rclone(
                        "copy",
                        f"{RUN_DEST}/adapters/{name}/{latest_ckpt}",
                        str(local_ckpt),
                        timeout=1200,
                        check=False,
                    )
                    # Adapter-level files only exist after the final save;
                    # skip missing ones instead of paying for rclone retries.
                    for fname in (
                        "adapter_config.json",
                        "adapter_model.safetensors",
                        "training_summary.json",
                    ):
                        if fname in adapter_listing.get(name, set()):
                            rclone(
                                "copyto",
                                f"{RUN_DEST}/adapters/{name}/{fname}",
                                str(local_adapter / fname),
                                timeout=300,
                                check=False,
                            )
                    if "registry.json" in run_entries:
                        rclone(
                            "copyto", f"{RUN_DEST}/registry.json",
                            str(ckpt_root / "registry.json"),
                            timeout=120, check=False,
                        )
                    if checkpoint_complete(local_ckpt):
                        prefetch_result["resume_adapter_dir"] = str(local_adapter)
                        prefetch_result["resume_checkpoint"] = str(local_ckpt)
                        log(f"RESUMING adapter={name} checkpoint={latest_ckpt}")
                        break
                    log(f"checkpoint {name}/{latest_ckpt} incomplete on Drive; trying older")
            except BaseException as exc:  # surfaced in the main thread
                prefetch_error.append(exc)

        def _prepare_corpus() -> None:
            try:
                from ingest import ingest_inbox
                from prepare_replay import prepare_replay

                inboxes = [
                    "training/selflearn_seed_inbox",
                    "training/selflearn_seed_inbox_v2",
                    "training/selflearn_seed_inbox_v3",
                    "training/selflearn_seed_inbox_v4",
                    "training/selflearn_seed_inbox_v5",
                    "training/selflearn_seed_inbox_v6",
                ]
                for inbox in inboxes:
                    report = ingest_inbox(str(WORK_DIR), inbox)
                    log(f"ingest {inbox.split('/')[-1]} appended={report['records_appended']}")
                manifest = prepare_replay(str(WORK_DIR), eval_fraction=0.1)
                log(
                    f"replay train={manifest['train_count']} eval={manifest['eval_count']} "
                    f"sha={manifest.get('corpus_sha256', '')[:16]}"
                )
            except BaseException as exc:  # surfaced in the main thread
                corpus_error.append(exc)

        prefetch_thread = threading.Thread(
            target=_prefetch_drive, name="drive-prefetch", daemon=True,
        )
        corpus_thread = threading.Thread(
            target=_prepare_corpus, name="corpus-prep", daemon=True,
        )
        prefetch_thread.start()
        corpus_thread.start()

        # 3. Base model: prefer the Drive cache (fast + repeatable across
        # Colab runtime resets), fall back to a Hugging Face download and
        # populate the cache afterwards.
        if not model_ready():
            MODEL_DIR.mkdir(parents=True, exist_ok=True)
            log("trying model cache on Drive ...")
            cache_ls = rclone("lsf", MODEL_CACHE, check=False)
            if cache_ls.returncode == 0 and cache_ls.stdout.strip():
                log("copying cached model from Drive ...")
                rclone(
                    "copy",
                    MODEL_CACHE,
                    str(MODEL_DIR),
                    "--transfers", "8",
                    "--checkers", "8",
                    timeout=1200,
                    check=False,
                )
            if not model_ready():
                log("model cache missing/incomplete - downloading from Hugging Face ...")
                # Parallel unthrottled per-file download with progress logs and
                # HTTP Range resume (small files already restored from Drive).
                if not hf_download_missing(max_workers=4):
                    raise SystemExit("MODEL_DOWNLOAD_FAILED")
                if not model_ready():
                    missing = [
                        name for name, size in MODEL_FILES
                        if not (MODEL_DIR / name).exists()
                        or (MODEL_DIR / name).stat().st_size != size
                    ]
                    log(f"model still incomplete after download: {missing}")
                    raise SystemExit("MODEL_INCOMPLETE")
                log("model downloaded and verified")
        log(f"model ready: {MODEL_DIR}")
        # Populate the Drive model cache in the background (shard by shard
        # across short-lived runtimes) so future boots skip the HF download.
        start_cache_uploads()

        # 5. Collect the Drive prefetch + corpus prep that ran alongside the
        # model download.
        prefetch_thread.join()
        corpus_thread.join()
        if prefetch_error:
            raise prefetch_error[0]
        if corpus_error:
            raise corpus_error[0]
        resume_adapter_dir: str | None = prefetch_result["resume_adapter_dir"]
        resume_checkpoint: str | None = prefetch_result["resume_checkpoint"]
        ckpt_root = WORK_DIR / "checkpoints"
        start_dir = pathlib.Path("/content/start_adapter_v5")

        # 6b. If training already completed in an earlier runtime (adapter root
        # has the final adapter files), skip straight to eval/gate/backup.
        completed_adapter_dir: pathlib.Path | None = None
        if resume_adapter_dir:
            la = pathlib.Path(resume_adapter_dir)
            if all(
                (la / f).exists()
                for f in ("adapter_model.safetensors", "adapter_config.json", "training_summary.json")
            ):
                completed_adapter_dir = la

        if completed_adapter_dir is not None:
            adapter_dir = completed_adapter_dir
            ckpt_root.mkdir(parents=True, exist_ok=True)
            summary = json.loads((adapter_dir / "training_summary.json").read_text(encoding="utf-8"))
            summary["adapter_dir"] = str(adapter_dir)
            from registry import load_registry, register_adapter, save_registry

            registry_file = ckpt_root / "registry.json"
            registry = load_registry(registry_file)
            if not any(int(e.get("version", 0)) == int(summary["version"]) for e in registry.get("adapters", [])):
                register_adapter(
                    registry,
                    version=int(summary["version"]),
                    adapter_dir=str(adapter_dir),
                    status="candidate",
                    metadata={
                        "base_model": summary.get("base_model"),
                        "corpus_sha256": summary.get("corpus_sha256"),
                        "train_records": summary.get("train_records"),
                        "tokenized_examples": summary.get("tokenized_examples"),
                        "init_adapter": summary.get("init_adapter"),
                        "training_seconds": summary.get("training_seconds"),
                        "final_train_loss": summary.get("metrics", {}).get("train_loss"),
                        "training_summary": str(adapter_dir / "training_summary.json"),
                    },
                )
                save_registry(registry_file, registry)
            log(f"TRAIN_ALREADY_COMPLETE adapter={adapter_dir.name} - skipping training")
        else:
            # 7. Corpus was already ingested/replayed by corpus-prep while the
            # model was downloading (see 2b above).

            # Wait for the background unsloth install (started before the model
            # download) before importing the training stack.
            if pip_proc is not None:
                log("waiting for background unsloth install ...")
                pip_t0 = time.time()
                pip_last_log = 0.0
                while pip_proc.poll() is None and time.time() - pip_t0 < 600:
                    if time.time() - pip_last_log >= 15:
                        pip_last_log = time.time()
                        log(f"unsloth install still running ({round(time.time() - pip_t0, 1)}s)")
                    time.sleep(2)
                pip_rc = pip_proc.poll()
                if pip_rc is None:
                    pip_proc.kill()
                    pip_rc = -9
                log(f"unsloth install finished rc={pip_rc} seconds={round(time.time() - pip_t0, 1)}")
                if pip_rc != 0:
                    pip_tail = (
                        pip_log_path.read_text(errors="ignore")[-500:]
                        if pip_log_path.exists() else ""
                    )
                    log(f"unsloth install failed; fallback will be used: {pip_tail}")
                    chk_bnb = subprocess.run(
                        [sys.executable, "-c", "import bitsandbytes"],
                        capture_output=True, text=True, timeout=60,
                    )
                    if chk_bnb.returncode != 0:
                        log("installing bitsandbytes for fallback ...")
                        run(
                            [sys.executable, "-m", "pip", "install", "-q", "bitsandbytes"],
                            timeout=300,
                        )

            # 8. Train (resumable + checkpoint-synced to Drive).
            from continual_train import build_parser, train

            train_args = [
                "--work-dir", str(WORK_DIR),
                "--base-model", str(MODEL_DIR),
                "--max-seq-len", "384",
                "--lora-r", "16",
                "--lr", "5e-5",
                "--epochs", "2",
                "--max-steps", str(MAX_STEPS),
                "--batch-size", "1",
                "--grad-accum", "4",
                "--save-steps", str(SAVE_STEPS),
                "--save-total-limit", str(SAVE_TOTAL_LIMIT),
                "--sync-dest", RUN_DEST,
                "--sync-seconds", str(SYNC_SECONDS),
                "--seed", "3407",
            ]
            if resume_adapter_dir:
                train_args += ["--resume-adapter-dir", resume_adapter_dir]
                if resume_checkpoint:
                    train_args += ["--resume-from-checkpoint", resume_checkpoint]
                    # If the run stopped before the final save, the adapter root has
                    # no adapter files yet; the latest checkpoint does.  Warm-start
                    # the LoRA structure from there and let Trainer restore state.
                    if not (pathlib.Path(resume_adapter_dir) / "adapter_config.json").exists():
                        train_args += ["--init-adapter", resume_checkpoint]
            else:
                train_args += ["--init-adapter", str(start_dir)]

            cfg = build_parser().parse_args(train_args)
            log("TRAIN_START")
            summary = train(cfg)
            adapter_dir = pathlib.Path(summary["adapter_dir"])
            log(
                f"TRAIN_DONE version={summary['version']} adapter={adapter_dir.name} "
                f"loss={summary['metrics'].get('train_loss')} seconds={summary['training_seconds']}"
            )
            # Best-effort sync of final adapter state + registry immediately
            # after training so eval/gate can resume in a later runtime.
            rclone("copy", str(adapter_dir), f"{RUN_DEST}/adapters/{adapter_dir.name}", timeout=900, check=False)
            rclone("copyto", str(ckpt_root / "registry.json"), f"{RUN_DEST}/registry.json", timeout=120, check=False)

        # 9. Evaluate on v1 + v2 + v3 (base and candidate).  Reports are
        # uploaded one by one, and restored from Drive on relaunch, so a reset
        # mid-eval only loses the evaluation that was in flight.
        from evaluate_adapter import build_parser as eval_parser
        from evaluate_adapter import evaluate
        from score_acceptance import evaluate_gate, load_benchmark, load_report, summarize_report

        eval_dir = WORK_DIR / "eval"
        eval_dir.mkdir(parents=True, exist_ok=True)
        rclone("copy", f"{RUN_DEST}/eval", str(eval_dir), timeout=300, check=False)
        rclone("copy", f"{V6_ADAPTER}/eval", str(eval_dir), timeout=300, check=False)
        benchmarks = [
            ("v1", "training/acceptance_benchmark_v1.json"),
            ("v2", "training/acceptance_benchmark_v2.json"),
            ("v3", "training/acceptance_benchmark_v3.json"),
        ]
        scores = {}
        for label, bench in benchmarks:
            bench_path = WORK_DIR / bench
            if not bench_path.exists():
                log(f"benchmark missing: {bench}")
                continue
            base_out = eval_dir / f"base_v6_{label}.json"
            cand_out = eval_dir / f"cand_v6_{label}.json"
            if not base_out.exists():
                log(f"EVAL base {label}")
                evaluate(eval_parser().parse_args([
                    "--work-dir", str(WORK_DIR),
                    "--base-model", str(MODEL_DIR),
                    "--benchmark", str(bench_path),
                    "--out", str(base_out),
                ]))
                rclone("copyto", str(base_out), f"{RUN_DEST}/eval/{base_out.name}", timeout=300, check=False)
                rclone("copyto", str(base_out), f"{V6_ADAPTER}/eval/{base_out.name}", timeout=300, check=False)
            else:
                log(f"EVAL base {label} restored")
            if not cand_out.exists():
                log(f"EVAL candidate {label}")
                evaluate(eval_parser().parse_args([
                    "--work-dir", str(WORK_DIR),
                    "--base-model", str(MODEL_DIR),
                    "--adapter", str(adapter_dir),
                    "--benchmark", str(bench_path),
                    "--out", str(cand_out),
                ]))
                rclone("copyto", str(cand_out), f"{RUN_DEST}/eval/{cand_out.name}", timeout=300, check=False)
                rclone("copyto", str(cand_out), f"{V6_ADAPTER}/eval/{cand_out.name}", timeout=300, check=False)
            else:
                log(f"EVAL candidate {label} restored")
            bm = load_benchmark(bench_path)
            base_report = load_report(base_out)
            cand_report = load_report(cand_out)
            base_summary = summarize_report(base_report, bm)
            cand_summary = summarize_report(cand_report, bm)
            gate = evaluate_gate(base_report, cand_report, bm, min_gain=1)
            scores[label] = {
                "base_pass": base_summary.get("pass"),
                "cand_pass": cand_summary.get("pass"),
                "count": cand_summary.get("count"),
                "base_failed_guards": base_summary.get("failed_guards"),
                "cand_failed_guards": cand_summary.get("failed_guards"),
                "promoted_by_gate": gate.get("promoted"),
                "gain": gate.get("gain"),
                "reasons": gate.get("reasons"),
            }
            log(f"SCORE {label}: {json.dumps(scores[label])}")
        # Upload eval reports early so results survive any later reset.
        rclone("copy", str(eval_dir), f"{RUN_DEST}/eval", timeout=600, check=False)

        # 10. Strict promotion gate on benchmark v1.  Idempotent across runtime
        # resets: if the decision is already recorded, reuse it.
        from promote_adapter import promote_or_reject
        from registry import get_adapter, load_registry as load_registry_state

        registry_file = WORK_DIR / "checkpoints" / "registry.json"
        reg_state = load_registry_state(registry_file)
        reg_entry = get_adapter(reg_state, int(summary["version"]))
        if reg_entry is not None and reg_entry.get("status") != "candidate":
            log(f"PROMOTE already decided status={reg_entry.get('status')}; skipping")
            result = {
                "adapter_version": int(summary["version"]),
                "status": reg_entry.get("status"),
                "promoted": reg_entry.get("status") == "promoted",
                "gate": reg_entry.get("gate"),
            }
        else:
            result = promote_or_reject(
                WORK_DIR,
                summary["version"],
                eval_dir / "base_v6_v1.json",
                eval_dir / "cand_v6_v1.json",
                benchmark_path=WORK_DIR / "training/acceptance_benchmark_v1.json",
                min_gain=1,
            )
            rclone("copyto", str(registry_file), f"{RUN_DEST}/registry.json", timeout=120, check=False)
        log(f"PROMOTE {json.dumps({k: str(v) for k, v in result.items()})}")

        # 11. Backup everything to the v6 adapter folder on Drive.
        log("backup start")
        for fname in ("adapter_model.safetensors", "adapter_config.json", "training_summary.json"):
            src = adapter_dir / fname
            if src.exists():
                rclone("copyto", str(src), f"{V6_ADAPTER}/{fname}", timeout=900, check=False)
        for gate_file in adapter_dir.glob("gate_result_*.json"):
            rclone("copyto", str(gate_file), f"{V6_ADAPTER}/gate/{gate_file.name}", timeout=120, check=False)
        rclone("copy", str(eval_dir), f"{V6_ADAPTER}/eval", timeout=900, check=False)
        registry_file = WORK_DIR / "checkpoints" / "registry.json"
        if registry_file.exists():
            rclone("copyto", str(registry_file), f"{V6_ADAPTER}/registry.json", timeout=120, check=False)
        bundle = WORK_DIR / "v6_artifacts.tar.xz"
        with tarfile.open(bundle, "w:xz") as tar:
            for fname in ("adapter_model.safetensors", "adapter_config.json", "training_summary.json"):
                src = adapter_dir / fname
                if src.exists():
                    tar.add(src, arcname=f"adapter/{fname}")
            for gate_file in adapter_dir.glob("gate_result_*.json"):
                tar.add(gate_file, arcname=f"adapter/gate/{gate_file.name}")
            for f in sorted(eval_dir.glob("*.json")):
                tar.add(f, arcname=f"eval/{f.name}")
            if registry_file.exists():
                tar.add(registry_file, arcname="registry.json")
        rclone("copyto", str(bundle), f"{V6_ADAPTER}/v6_artifacts.tar.xz", timeout=900, check=False)
        status = {
            "completed_at": datetime.now().isoformat(timespec="seconds"),
            "adapter": adapter_dir.name,
            "version": summary["version"],
            "train_lock": summary["metrics"].get("train_loss"),
            "training_seconds": summary["training_seconds"],
            "scores": scores,
            "promotion": {k: str(v) for k, v in result.items()},
        }
        status_path = WORK_DIR / "v6_final_status.json"
        status_path.write_text(json.dumps(status, indent=2), encoding="utf-8")
        rclone("copyto", str(status_path), f"{RUN_DEST}/v6_final_status.json", timeout=120, check=False)
        rclone("copyto", str(status_path), f"{V6_ADAPTER}/v6_final_status.json", timeout=120, check=False)
        log(f"V6_LAUNCHER_DONE {json.dumps(status)}")
    finally:
        try:
            subprocess.run(
                ["rclone", "copyto", str(LOG_PATH), f"{RUN_DEST}/v6_run.log"],
                capture_output=True,
                text=True,
                timeout=60,
            )
        except Exception:
            pass
        stop.set()


if __name__ == "__main__":
    main()
