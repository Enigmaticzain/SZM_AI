# Reproducible Unsloth installation for Google Colab (official method)
# Source: https://github.com/unslothai/unsloth (README + auto_installer)
#
# Run these cells in a Colab notebook with an NVIDIA GPU runtime (e.g. T4).

echo "=== Install Unsloth (official Colab method) ==="
pip install -q unsloth
pip install -q --no-deps trl peft accelerate bitsandbytes transformers datasets

echo "=== Verify ==="
python - <<'PY'
import torch, unsloth
print("PyTorch:", torch.__version__)
print("CUDA available:", torch.cuda.is_available(), "| CUDA:", torch.version.cuda)
if torch.cuda.is_available():
    print("GPU:", torch.cuda.get_device_name(0))
print("Unsloth:", getattr(unsloth, "__version__", "unknown"))
PY
