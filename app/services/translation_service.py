"""
app/services/translation_service.py

Wraps the NLLB translation model. This is the only module that talks
directly to HuggingFace/transformers — routers never call transformers
functions directly, they go through this service.

NOTE: we load the model/tokenizer directly (AutoTokenizer +
AutoModelForSeq2SeqLM) instead of using pipeline("translation", ...) —
newer transformers versions (5.x) removed the "translation" pipeline
shortcut, so this approach is more version-stable.
"""

from functools import lru_cache
from transformers import AutoTokenizer, AutoModelForSeq2SeqLM

MODEL_NAME = "facebook/nllb-200-distilled-600M"

LANG_CODE_MAP = {
    "fr": "fra_Latn",
    "en": "eng_Latn",
    "ar": "arb_Arab",
    "es": "spa_Latn",
    "de": "deu_Latn",
    "it": "ita_Latn",
    "pt": "por_Latn",
    "nl": "nld_Latn",
    "tr": "tur_Latn",
    "ru": "rus_Cyrl",
    "zh": "zho_Hans",
    "ja": "jpn_Jpan",
    "ko": "kor_Hang",
    "hi": "hin_Deva",
}


@lru_cache(maxsize=1)
def get_model_and_tokenizer():
    tokenizer = AutoTokenizer.from_pretrained(MODEL_NAME)
    model = AutoModelForSeq2SeqLM.from_pretrained(MODEL_NAME)
    return model, tokenizer


def translate(text: str, source_lang: str, target_lang: str) -> tuple[str, float]:
    model, tokenizer = get_model_and_tokenizer()

    src_code = LANG_CODE_MAP.get(source_lang)
    tgt_code = LANG_CODE_MAP.get(target_lang)
    if not src_code or not tgt_code:
        raise ValueError(f"Unsupported language pair: {source_lang} -> {target_lang}")

    tokenizer.src_lang = src_code
    inputs = tokenizer(text, return_tensors="pt")

    forced_bos_token_id = tokenizer.convert_tokens_to_ids(tgt_code)
    generated_tokens = model.generate(
        **inputs,
        forced_bos_token_id=forced_bos_token_id,
        max_length=512,
        num_beams=4,
        early_stopping=True,
    )

    translated_text = tokenizer.batch_decode(generated_tokens, skip_special_tokens=True)[0]
    confidence = 0.9
    return translated_text, confidence
