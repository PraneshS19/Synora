"""Explicit setup command for the local model caches."""

from huggingface_hub import snapshot_download
import whisper

from app.providers.translation import CHECKPOINT_REVISIONS


if __name__ == "__main__":
    snapshot_download("BAAI/bge-small-en-v1.5", revision="5c38ec7c405ec4b44b94cc5a9bb96e735b38267a")
    for model, revision in CHECKPOINT_REVISIONS.items():
        snapshot_download(model, revision=revision)
    whisper.load_model("base", device="cpu")
