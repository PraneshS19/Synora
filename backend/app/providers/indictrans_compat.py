"""Narrow Transformers v5 adapter for the two pinned Rotary checkpoints.

The original architecture and weights remain unchanged. Generation deliberately
uses full decoder prefixes (no KV cache), matching SYNORA's verified v4 path.
No installed package or shared class is patched.
"""

import importlib

import torch
from transformers import PreTrainedModel
from transformers.dynamic_module_utils import get_class_from_dynamic_module


def load_rotary_model(model_repo: str, revision: str, **options):
    base = get_class_from_dynamic_module(
        "modeling_rotary_indictrans.RotaryIndicTransForConditionalGeneration",
        model_repo, revision=revision, local_files_only=True,
    )

    class RotaryModel(base):
        # v5 requires an explicit target -> source mapping rather than a list.
        _tied_weights_keys = {"lm_head.weight": "model.decoder.embed_tokens.weight"}

        def tie_weights(self, *args, **kwargs):
            return PreTrainedModel.tie_weights(self, *args, **kwargs)

    model = RotaryModel.from_pretrained(
        model_repo, revision=revision, local_files_only=True,
        attn_implementation="eager", **options,
    )
    # v5's meta/empty initialization does not retain these non-persistent,
    # checkpoint-absent buffers. Recompute with the original constructor AFTER
    # loading; finite but uninitialized values otherwise silently corrupt RoPE.
    rotary_type = importlib.import_module(base.__module__).RotaryEmbedding
    with torch.no_grad():
        for module in model.modules():
            if isinstance(module, rotary_type):
                rebuilt = rotary_type(
                    dim=module.inv_freq.numel() * 2,
                    max_seq_len=module.max_seq_len,
                    **model.config.rope_args,
                )
                for name in ("inv_freq", "cached_cos", "cached_sin"):
                    setattr(module, name, getattr(rebuilt, name))
    return model
