import sys
import os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..')))

from app.services.translation_service import translate

tokens = [
    "MEDTERM0X",
    "ZZZ0ZZZ",
    "QQQ0QQQ",
    "TGT0TGT",
    "__0__",
    "XX0XX",
    "X0X",
    "G0G"
]

for token in tokens:
    text = f"hi doctor i have {token}"
    res, conf = translate(text, "en", "fr")
    print(f"Token: {token} -> Translated: {res}")