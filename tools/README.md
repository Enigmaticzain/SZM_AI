# tools/ — Colab MCP bridge and v6 launch helpers

These exist because opencode's built-in `colab-local` MCP entry failed to
connect in some sessions (the remote `colab` MCP always needs OAuth).
`mcp_bridge.py` spawns `colab-mcp` itself over stdio and exposes a unix
socket; `colab_exec.py` wraps the notebook tools.

No secrets are stored here. `v6_launch.py` reads
`~/.config/rclone/rclone.conf` at runtime and embeds it (base64) only in the
one-off bootstrap cell sent to the Colab VM.

## Recovery after a host reboot (Chrome must be running)

1. Start the bridge with a BROWSER wrapper that opens the Colab proxy URL in
   the MUSTUFA profile (Chrome `Profile 3`):

   ```sh
   cat > /tmp/opencode/open_colab_profile3.sh <<'EOF'
   #!/bin/sh
   nohup google-chrome --profile-directory="Profile 3" "$1" >/tmp/opencode/chrome_open.log 2>&1 &
   EOF
   chmod +x /tmp/opencode/open_colab_profile3.sh
   cd /home/szm7226/SZM_AI_repo_audit
   setsid nohup python3 tools/mcp_bridge.py serve \
     --socket /tmp/opencode/mcp.sock --log /tmp/opencode/mcp_bridge.log \
     --env BROWSER=/tmp/opencode/open_colab_profile3.sh \
     -- uvx git+https://github.com/googlecolab/colab-mcp -l /tmp/opencode/colablogs \
     > /tmp/opencode/bridge_daemon.log 2>&1 &
   ```

   (Use `Profile 3` = mustufamerchant@gmail.com or `Profile 1` =
   merchantmohammadzain@gmail.com. Colab account may change; Drive stays
   on rclone with the local config.)

2. Open the proxy tab and wait for it to connect:

   ```sh
   python3 tools/mcp_bridge.py call \
     '{"method":"tools/call","name":"open_colab_browser_connection","arguments":{},"timeout":130}'
   python3 tools/mcp_bridge.py call '{"method":"tools/list","timeout":30}'
   ```

   The tool returns `true` only if the page held the WS. If it returns
   `false`, check the page: the runtime must be fully connected
   ("Connected to ... (GPU)"); if the tab is a background tab, focus the
   Chrome window and press Reload, then re-run `open_colab_browser_connection`.

3. Confirm the GPU:

   ```sh
   python3 tools/colab_exec.py exec 'import os,subprocess; print(os.environ.get("COLAB_GPU"), subprocess.run(["bash","-lc","nvidia-smi --query-gpu=name,memory.total --format=csv,noheader"],capture_output=True,text=True).stdout)'
   ```

   If it prints a CPU runtime, switch the runtime type through the Colab UI
   (AT-SPI): open the "Change runtime type" dialog, select the T4 GPU radio
   (`Atspi.Action.do_action(radio, 0)`), press `Save`, then confirm `OK` on
   "Disconnect and delete runtime". Probe again; expect host change + T4.

4. Launch v6 (idempotent; resumes from Drive checkpoints if any):

   ```sh
   python3 tools/v6_launch.py
   ```

## Monitoring

```sh
python3 tools/v6_monitor.py
```

## Watchdog (auto-relaunch after runtime resets)

Colab has replaced the T4 VM mid-run several times (new host, `/content`
wiped). The watchdog polls the Drive state files; when they go stale it
probes the VM via the bridge and, if the GPU is up but the launcher process
is gone, re-runs `tools/v6_launch.py` (which resumes from the newest complete
checkpoint). It exits once `v6_final_status.json` is on Drive.

```sh
setsid nohup python3 -u tools/v6_watchdog.py \
  >/tmp/opencode/v6_watchdog.log 2>&1 &
tail -f /tmp/opencode/v6_watchdog.log
```

If the watchdog logs `NEEDS_T4_SWITCH`, the runtime came back as CPU: switch
it to T4 via the Colab UI (step 3 above) and the watchdog will relaunch on
its next stale check. The watchdog dies with the host, so after a host reboot
start the bridge and watchdog again.

The launcher streams its log to `szm-drive:SZM/AI/Runs/v6_20261218/v6_run.log`
and writes `train_progress.log` + `run_status.json` there, so monitoring works
even if the local MCP bridge is down.

## Notebook facts

- Colab MCP socket stays open only while the runtime is fully connected; a
  scratchpad that is still "Connecting" drops the socket.
- The v6 launcher syncs a checkpoint + progress to Drive every 30 s / 100 steps
  and resumes from the newest Drive checkpoint on relaunch.
- The code tarball on Drive is `szm-drive:SZM/AI/Checkpoints/szm_ai_v6_code_r2.tar.gz`
  and must match MD5 `05197b16d840a4884a3d00fd9dcf558e` (built from
  `szm_ai/ training/ tests/`). The previous tarball (`szm_ai_v6_code.tar.gz`,
  MD5 `b6cafe0a063efd7116e7a37e021137be`) is kept as history.

## Short-lived runtime mode (Dec 25)

Colab free-tier T4 runtimes were being reclaimed every ~1-4 minutes, so the
launcher was changed to:

- overlap Drive prefetch (warm-start v5 adapter + newest complete resume
  checkpoint) and corpus ingest/replay with the HF model download
- skip incomplete Drive checkpoints before copying them
- mirror downloaded model files to the Drive model cache in the background
  (`--size-only`, shard by shard across runtimes)
- save every 5 steps and keep 8 local checkpoints

The single-cell variant for pasting into any Colab GPU runtime (no local
bridge/watchdog needed) is generated from the same template at
`/tmp/opencode/v6_SINGLE_COLAB_CELL.py`.
