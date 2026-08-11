# API Contract — Medical Translation Micro-service

Version: `v1` · Base path: `/api/v1` · Format: JSON (except file uploads, which use `multipart/form-data`)

This document is the source of truth for request/response shapes. Both developers implement
against this contract independently — if you need to change a field, update this file first,
commit it (`docs: update API contract - <reason>`), then update the code.

---

## 1. Endpoints overview

| Method | Path                     | Purpose                                      |
|--------|--------------------------|-----------------------------------------------|
| GET    | `/health`                | Liveness check                                |
| POST   | `/translate/text`        | Translate raw text (manual input)             |
| POST   | `/translate/document`    | Extract + translate text from an uploaded file|
| GET    | `/languages`             | List supported language codes                 |

---

## 2. `GET /health`

**Response `200 OK`**
```json
{
  "status": "ok",
  "version": "1.0.0"
}
```

---

## 3. `POST /translate/text`

Translates raw text submitted directly (e.g. from a form field).

### Request

```json
{
  "text": "Patient présente une hypertension artérielle.",
  "source_lang": "fr",
  "target_lang": "en"
}
```

| Field         | Type   | Required | Notes                                                                 |
|---------------|--------|----------|------------------------------------------------------------------------|
| `text`        | string | yes      | 1–5000 characters. Reject empty/whitespace-only strings.              |
| `source_lang` | string | no       | ISO 639-1 code (`fr`, `en`, `ar`...). If omitted, service auto-detects.|
| `target_lang` | string | yes      | ISO 639-1 code.                                                       |

### Response `200 OK`

```json
{
  "original_text": "Patient présente une hypertension artérielle.",
  "translated_text": "Patient presents with arterial hypertension.",
  "source_lang": "fr",
  "target_lang": "en",
  "source_lang_detected": false,
  "confidence": 0.94,
  "source_type": "manual",
  "matched_glossary_terms": ["hypertension artérielle"],
  "processing_time_ms": 187
}
```

| Field                     | Type    | Notes                                                              |
|---------------------------|---------|----------------------------------------------------------------------|
| `original_text`           | string  | Text as received, after normalization (whitespace/casing cleanup). |
| `translated_text`         | string  | Final translated output.                                            |
| `source_lang`              | string  | Language actually used for translation (detected or provided).      |
| `source_lang_detected`     | boolean | `true` if `source_lang` was auto-detected rather than provided.     |
| `confidence`               | float   | 0.0–1.0. Model/engine confidence score for the translation.         |
| `source_type`               | string  | `"manual"` for this endpoint, `"ocr"` for the document endpoint.    |
| `matched_glossary_terms`   | array   | Medical terms from the glossary detected and protected in this text.|
| `processing_time_ms`       | integer | Total server-side processing time.                                  |

---

## 4. `POST /translate/document`

Extracts text from an uploaded file (image or PDF) via OCR, then translates it.

### Request

`multipart/form-data` with fields:

| Field         | Type   | Required | Notes                                                             |
|---------------|--------|----------|--------------------------------------------------------------------|
| `file`        | file   | yes      | Accepted types: `.png`, `.jpg`, `.jpeg`, `.pdf`. Max size: 10 MB.  |
| `target_lang` | string | yes      | ISO 639-1 code.                                                    |
| `source_lang` | string | no       | ISO 639-1 code. If omitted, auto-detect after OCR extraction.      |

### Response `200 OK`

Same shape as `/translate/text`, with two additions:

```json
{
  "original_text": "Patient presente une hypertension arterielle",
  "translated_text": "Patient presents with arterial hypertension",
  "source_lang": "fr",
  "target_lang": "en",
  "source_lang_detected": true,
  "confidence": 0.89,
  "source_type": "ocr",
  "matched_glossary_terms": ["hypertension artérielle"],
  "processing_time_ms": 1240,
  "ocr_confidence": 0.81,
  "page_count": 1
}
```

| Field             | Type    | Notes                                                                 |
|--------------------|---------|-------------------------------------------------------------------------|
| `ocr_confidence`  | float   | 0.0–1.0. Confidence returned by the OCR engine, separate from translation confidence. |
| `page_count`       | integer | Number of pages processed (relevant for multi-page PDFs).             |

> Note: `ocr_confidence` and `confidence` are intentionally separate — a translation can be
> highly confident on badly-extracted text. Keeping them apart makes debugging much easier.

---

## 5. `GET /languages`

Returns the languages the service currently supports, so the mobile app can populate a picker.

**Response `200 OK`**
```json
{
  "languages": [
    { "code": "fr", "name": "French" },
    { "code": "en", "name": "English" },
    { "code": "ar", "name": "Arabic" }
  ]
}
```

---

## 6. Error format

All errors follow the same shape, regardless of endpoint:

```json
{
  "error": {
    "code": "UNSUPPORTED_FILE_TYPE",
    "message": "File type '.docx' is not supported. Accepted types: png, jpg, jpeg, pdf.",
    "details": null
  }
}
```

| HTTP status | `code`                   | When it happens                                           |
|-------------|--------------------------|-------------------------------------------------------------|
| 400         | `INVALID_INPUT`          | Empty text, missing required field, malformed request body. |
| 413         | `FILE_TOO_LARGE`         | Uploaded file exceeds the 10 MB limit.                       |
| 415         | `UNSUPPORTED_FILE_TYPE`  | File extension not in the accepted list.                     |
| 422         | `UNSUPPORTED_LANGUAGE`   | `target_lang` (or provided `source_lang`) not in `/languages`.|
| 500         | `OCR_EXTRACTION_FAILED`  | OCR engine crashed or returned no usable text.                |
| 502         | `TRANSLATION_ENGINE_ERROR`| Translation model/API failed or returned an invalid response.|
| 504         | `TRANSLATION_TIMEOUT`    | Translation took longer than the configured timeout.          |

Never return a raw stack trace or a generic `500` with no `code` — every failure path must map
to one of the codes above so the mobile app can react appropriately (retry, show a specific
message, etc.).

---

## 7. Field conventions (apply across all endpoints)

- **Language codes**: always ISO 639-1, lowercase (`fr`, not `FR` or `french`).
- **Confidence scores**: always a float between `0.0` and `1.0`, never a percentage string.
- **Timestamps/durations**: milliseconds as integers, not floats or strings.
- **Empty vs. null**: use `null` for "not applicable" (e.g. `page_count` on a text-only request
  isn't included at all — don't send `null` for fields that simply don't apply to that endpoint).
- **Text encoding**: UTF-8 throughout; don't strip accented characters during normalization.

---

## 8. Pydantic models (reference mapping)

Use this contract to derive your `app/models/schemas.py` classes, e.g.:

```python
class TranslateTextRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=5000)
    source_lang: str | None = None
    target_lang: str

class TranslateResponse(BaseModel):
    original_text: str
    translated_text: str
    source_lang: str
    target_lang: str
    source_lang_detected: bool
    confidence: float
    source_type: Literal["manual", "ocr"]
    matched_glossary_terms: list[str]
    processing_time_ms: int
    ocr_confidence: float | None = None
    page_count: int | None = None
```

---

## 9. Change log

| Date       | Change                          | Author |
|------------|----------------------------------|--------|
| YYYY-MM-DD | Initial contract                 |        |

> Add a row here every time this file changes, so both developers know what shifted and why.

medical-translation-service/
├── main.py                      # FastAPI app instance, includes routers, startup/shutdown events
├── requirements.txt
├── .env.example                 # env var template (no real secrets committed)
├── .gitignore
├── API_CONTRACT.md
├── README.md
│
├── app/
│   ├── __init__.py
│   ├── config.py                # Settings class (pydantic-settings): env vars, model paths, limits
│   │
│   ├── routers/                 # HTTP layer only — no business logic here
│   │   ├── __init__.py
│   │   ├── health.py            # GET /health
│   │   ├── translate.py         # POST /translate/text, POST /translate/document
│   │   └── languages.py         # GET /languages
│   │
│   ├── services/                # Business logic — this is where the pipeline actually lives
│   │   ├── __init__.py
│   │   ├── ocr_service.py       # wraps Tesseract/EasyOCR extraction
│   │   ├── nlp_service.py       # text normalization, language detection
│   │   ├── glossary_service.py  # medical term detection + protection logic
│   │   ├── translation_service.py # calls NLLB/HF pipeline or external API
│   │   └── pipeline.py          # orchestrates: normalize → glossary → translate → structure output
│   │
│   ├── database/                # keep as-is — only needed if you persist requests/logs/glossary in DB
│   │   ├── __init__.py
│   │   ├── connection.py        # DB engine/session setup
│   │   └── models.py            # SQLAlchemy models (if you store history, not required for MVP)
│   │
│   ├── schemas/                 # Pydantic request/response models — derived from API_CONTRACT.md
│   │   ├── __init__.py
│   │   ├── translate.py         # TranslateTextRequest, TranslateResponse, etc.
│   │   └── errors.py            # ErrorResponse model matching the error format section
│   │
│   ├── core/                    # cross-cutting concerns
│   │   ├── __init__.py
│   │   ├── exceptions.py        # custom exceptions (OCRExtractionError, UnsupportedLanguageError...)
│   │   ├── exception_handlers.py # maps exceptions → the standard error JSON shape
│   │   └── logging.py           # request logging, processing_time_ms tracking
│   │
│   ├── data/
│   │   └── medical_glossary.json # your glossary source file (term → protected translation)
│   │
│   └── utils/
│       ├── __init__.py
│       ├── file_validation.py   # file type/size checks before OCR
│       └── text_cleaning.py     # low-level string helpers used by nlp_service
│
└── tests/
    ├── __init__.py
    ├── conftest.py               # pytest fixtures (test client, sample files)
    ├── test_health.py
    ├── test_translate_text.py
    ├── test_translate_document.py
    ├── test_glossary_regression.py  # the medical term non-regression suite
    └── fixtures/
        ├── sample_prescription.png
        └── sample_scan.pdf