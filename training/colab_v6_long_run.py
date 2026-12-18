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
CODE_TARBALL = "szm-drive:SZM/AI/Checkpoints/szm_ai_v6_code.tar.gz"
MODEL_DIR = pathlib.Path("/content/model_dl/kimi_distilled_9b")
MODEL_REPO = "khazarai/Qwen3.5-9B-Kimi-k3-Distilled"
V5_ADAPTER = "szm-drive:SZM/AI/Adapters/selflearn-v5_20261218"
V6_ADAPTER = "szm-drive:SZM/AI/Adapters/selflearn-v6_20261218"
RUN_DEST = "szm-drive:SZM/AI/Runs/v6_20261218"
LOG_PATH = pathlib.Path("/content/v6_run.log")

SAVE_STEPS = 200
SAVE_TOTAL_LIMIT = 2
MAX_STEPS = 2700
SYNC_SECONDS = 30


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

        # 3. Base model (needs re-download after every runtime reset).
        if not (MODEL_DIR / "config.json").exists():
            log("downloading base model ...")
            run(
                [
                    sys.executable,
                    "-c",
                    (
                        "from huggingface_hub import snapshot_download; "
                        f"snapshot_download(repo_id={MODEL_REPO!r}, "
                        f"local_dir={str(MODEL_DIR)!r}, local_dir_use_symlinks=False)"
                    ),
                ],
                timeout=1200,
                check=True,
            )
        log(f"model ready: {MODEL_DIR}")

        # 4. Unsloth (fast path; falls back to plain transformers if absent).
        check_unsloth = run([sys.executable, "-c", "import unsloth"], timeout=60)
        if check_unsloth.returncode != 0:
            log("installing unsloth ...")
            run(
                [
                    sys.executable,
                    "-m",
                    "pip",
                    "install",
                    "-q",
                    "unsloth[colab]@git+https://github.com/unslothai/unsloth.git",
                ],
                timeout=900,
            )
        log("unsloth step done")

        # 5. Warm-start adapter v5 (only if not resuming this round).
        start_dir = pathlib.Path("/content/start_adapter_v5")
        start_dir.mkdir(parents=True, exist_ok=True)
        for fname in ("adapter_model.safetensors", "adapter_config.json"):
            if not (start_dir / fname).exists():
                rclone("copyto", f"{V5_ADAPTER}/{fname}", str(start_dir / fname))

        # 6. Resume detection from Drive.
        resume_adapter_dir: str | None = None
        resume_checkpoint: str | None = None
        ckpt_root = WORK_DIR / "checkpoints"
        ls = rclone("lsf", f"{RUN_DEST}/adapters", check=False)
        if ls.returncode == 0 and ls.stdout.strip():
            log(f"resume candidates on Drive: {ls.stdout.split()}")
            (ckpt_root / "adapters").mkdir(parents=True, exist_ok=True)
            rclone("copy", f"{RUN_DEST}/adapters", str(ckpt_root / "adapters"), timeout=1200)
            get_reg = rclone("copyto", f"{RUN_DEST}/registry.json", str(ckpt_root / "registry.json"), check=False)
            log(f"registry restored rc={get_reg.returncode}")
            candidates = []
            for child in (ckpt_root / "adapters").glob("v*"):
                steps = []
                for ckpt in child.glob("checkpoint-*"):
                    suffix = ckpt.name.split("-")[-1]
                    if suffix.isdigit():
                        steps.append((int(suffix), ckpt))
                if steps:
                    steps.sort()
                    candidates.append((steps[-1][0], child, steps[-1][1]))
            if candidates:
                candidates.sort()
                _, best_dir, best_ckpt = candidates[-1]
                resume_adapter_dir = str(best_dir)
                resume_checkpoint = str(best_ckpt)
                log(f"RESUMING adapter={best_dir.name} checkpoint={best_ckpt.name}")

        # 7. Corpus: ingest v1-v6, build replay split.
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
        # Best-effort sync of final adapter state immediately after training.
        rclone("copy", str(adapter_dir), f"{RUN_DEST}/adapters/{adapter_dir.name}", timeout=900, check=False)

        # 9. Evaluate on v1 + v2 + v3 (base and candidate).
        from evaluate_adapter import build_parser as eval_parser
        from evaluate_adapter import evaluate
        from score_acceptance import evaluate_gate, load_benchmark, load_report, summarize_report

        eval_dir = WORK_DIR / "eval"
        eval_dir.mkdir(parents=True, exist_ok=True)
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
            log(f"EVAL base {label}")
            evaluate(eval_parser().parse_args([
                "--work-dir", str(WORK_DIR),
                "--base-model", str(MODEL_DIR),
                "--benchmark", str(bench_path),
                "--out", str(base_out),
            ]))
            log(f"EVAL candidate {label}")
            evaluate(eval_parser().parse_args([
                "--work-dir", str(WORK_DIR),
                "--base-model", str(MODEL_DIR),
                "--adapter", str(adapter_dir),
                "--benchmark", str(bench_path),
                "--out", str(cand_out),
            ]))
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

        # 10. Strict promotion gate on benchmark v1.
        from promote_adapter import promote_or_reject

        result = promote_or_reject(
            WORK_DIR,
            summary["version"],
            eval_dir / "base_v6_v1.json",
            eval_dir / "cand_v6_v1.json",
            benchmark_path=WORK_DIR / "training/acceptance_benchmark_v1.json",
            min_gain=1,
        )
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
