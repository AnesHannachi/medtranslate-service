# API Contract — Medical Translation Micro-service

Version: `v2` (corrected against cahier des charges) · Base path: `/api/v1` · Format: JSON
(except file uploads, which use `multipart/form-data`)

This document is the source of truth for request/response shapes. Both developers implement
against this contract independently — if you need to change a field, update this file first,
commit it (`docs: update API contract - <reason>`), then update the code.

---

## 1. Endpoints overview

| Method | Path                     | Purpose                                                     |
|--------|--------------------------|------------------------------------------------------------------|
| GET    | `/health`                | Liveness check                                                    |
| POST   | `/translate/text`        | Translate raw text (manual input)                                 |
| POST   | `/translate/document`    | Extract + translate text from an uploaded file                    |
| POST   | `/translate/structured`  | **New.** Translate an arbitrary structured JSON payload, preserving its shape |
| POST   | `/translate/profile`     | **New (extension).** Translate a medical profile (QR-code flow) — built on top of `/translate/structured` |
| GET    | `/languages`             | List supported language codes                                     |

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
  "request_id": "REQ-001",
  "data_type": "medical_text",
  "text": "Patient présente une hypertension artérielle.",
  "source_language": "fr",
  "target_language": "en"
}
```

| Field              | Type   | Required | Notes                                                                 |
|--------------------|--------|----------|--------------------------------------------------------------------------|
| `request_id`       | string | **yes**  | **Corrected.** Was missing. Caller-generated, unique per operation — required for end-to-end traceability (cahier §12). |
| `data_type`        | string | **yes**  | **Corrected.** Was missing. `"medical_text"` for this endpoint (cahier §8 example). |
| `text`             | string | yes      | 1–5000 characters. Reject empty/whitespace-only strings.                 |
| `source_language`  | string | no       | **Renamed** from `source_lang` to match cahier §8's field naming exactly. ISO 639-1 code. If omitted, service auto-detects. |
| `target_language`  | string | yes      | **Renamed** from `target_lang`, same reason. ISO 639-1 code.             |

### Response `200 OK`

```json
{
  "success": true,
  "request_id": "REQ-001",
  "data_type": "medical_text",
  "original_text": "Patient présente une hypertension artérielle.",
  "translated_text": "Patient presents with arterial hypertension.",
  "source_language": "fr",
  "target_language": "en",
  "source_language_detected": false,
  "confidence": 0.94,
  "source_type": "manual",
  "matched_glossary_terms": ["hypertension artérielle"],
  "translation_skipped": false,
  "processing_time_ms": 187
}
```

| Field                        | Type    | Notes                                                              |
|------------------------------|---------|------------------------------------------------------------------------|
| `success`                    | boolean | **Corrected.** Was missing from success responses too — added for symmetry with the error format (cahier §11). |
| `request_id`                 | string  | **Corrected.** Echoed from the request so the caller can match response to request in logs. |
| `data_type`                  | string  | **Corrected.** Echoed from the request. |
| `original_text`              | string  | Text as received, after normalization.                                 |
| `translated_text`            | string  | Final translated output.                                                |
| `source_language`             | string  | **Renamed.** Language actually used for translation.                    |
| `target_language`             | string  | **Renamed.**                                                             |
| `source_language_detected`    | boolean | **Renamed** from `source_lang_detected`.                                |
| `confidence`                  | float   | 0.0–1.0. Engine confidence score.                                       |
| `source_type`                  | string  | `"manual"` \| `"ocr"` \| `"structured"` \| `"profile"` — **extended**, was only `"manual"`/`"ocr"`. |
| `matched_glossary_terms`      | array   | Medical terms from the glossary detected and protected in this text.    |
| `translation_skipped`         | boolean | **New.** `true` when `source_language == target_language` — engine wasn't called, text is echoed as-is. |
| `processing_time_ms`          | integer | Total server-side processing time.                                      |

---

## 4. `POST /translate/document`

Extracts text from an uploaded file (image or PDF) via OCR, then translates it.

### Request

`multipart/form-data` with fields:

| Field              | Type   | Required | Notes                                                             |
|--------------------|--------|----------|------------------------------------------------------------------------|
| `request_id`       | string | **yes**  | **Corrected.** Was missing — same traceability requirement as above.   |
| `data_type`        | string | **yes**  | **Corrected.** `"document"` for this endpoint.                         |
| `file`             | file   | yes      | Accepted types: `.png`, `.jpg`, `.jpeg`, `.pdf`. Max size: 10 MB.       |
| `target_language`  | string | yes      | **Renamed** from `target_lang`.                                        |
| `source_language`  | string | no       | **Renamed** from `source_lang`. If omitted, auto-detect after OCR.     |
| `output_format`    | string | no       | **New.** `"flat"` (default) or `"reconstruction"`. See §4a — required when the caller intends to forward the result to the reconstruction microservice (cahier §10). |

### Response `200 OK` (`output_format: "flat"`, default)

Same shape as `/translate/text`, plus:

```json
{
  "success": true,
  "request_id": "REQ-001",
  "data_type": "document",
  "original_text": "Patient presente une hypertension arterielle",
  "translated_text": "Patient presents with arterial hypertension",
  "source_language": "fr",
  "target_language": "en",
  "source_language_detected": true,
  "confidence": 0.89,
  "source_type": "ocr",
  "matched_glossary_terms": ["hypertension artérielle"],
  "translation_skipped": false,
  "processing_time_ms": 1240,
  "ocr_confidence": 0.81,
  "page_count": 1
}
```

| Field             | Type    | Notes                                                                            |
|---------------------|---------|-------------------------------------------------------------------------------------|
| `ocr_confidence`  | float   | 0.0–1.0. Confidence returned by the OCR engine, separate from translation confidence.|
| `page_count`       | integer | Number of pages processed.                                                          |

### 4a. Response `200 OK` (`output_format: "reconstruction"`) — **New**

Cahier §10 requires this shape when the result is handed to the (external) reconstruction
microservice — a flat `translated_text` string loses the page/position information MS3 needs.

```json
{
  "success": true,
  "request_id": "REQ-001",
  "data_type": "document",
  "document_id": "DOC-001",
  "source_language": "fr",
  "target_language": "en",
  "document_type": "pdf",
  "translated_content": [
    { "page": 1, "type": "text", "original": "Diagnostic", "translated": "Diagnosis" },
    { "page": 1, "type": "text", "original": "Hypertension artérielle", "translated": "Arterial hypertension" }
  ],
  "processing_time_ms": 1240
}
```

This mirrors the exact structure of the cahier's §10 example, so it can be forwarded to MS3
without transformation.

---

## 5. `POST /translate/structured` — **New**

Translates an arbitrary structured JSON payload while **preserving its exact shape** — the
central requirement of cahier §7 ("un point essentiel du projet"). Only string values recognized
as translatable medical text are translated; identifiers, dates, numbers, dosages, and codes are
left untouched, at any nesting depth.

### Request

```json
{
  "request_id": "REQ-003",
  "data_type": "structured",
  "source_language": "fr",
  "target_language": "en",
  "content": {
    "patient": {
      "name": "Ahmed",
      "diagnosis": "Hypertension",
      "treatment": "Amlodipine"
    }
  }
}
```

| Field     | Type   | Required | Notes                                                                     |
|-----------|--------|----------|--------------------------------------------------------------------------|
| `content` | object | yes      | Any JSON object/array, any depth. Values not recognized as translatable (numbers, dosages, codes, identifiers, dates) are passed through unchanged. |

### Response `200 OK`

```json
{
  "success": true,
  "request_id": "REQ-003",
  "data_type": "structured",
  "source_language": "fr",
  "target_language": "en",
  "confidence": 0.91,
  "source_type": "structured",
  "matched_glossary_terms": ["hypertension"],
  "translation_skipped": false,
  "processing_time_ms": 143,
  "content": {
    "patient": {
      "name": "Ahmed",
      "diagnosis": "Hypertension",
      "treatment": "Amlodipine"
    }
  }
}
```

`content` in the response has the **identical structure** to the request — same keys, same
nesting — with only the translatable leaf values changed.

---

## 6. `POST /translate/profile` — Extension (QR-code flow)

Built directly on top of `/translate/structured` — do not fork the translation logic. Used when
a third party scans a patient's medical QR code and lands on the public profile page; there is
no reconstruction step afterward.

### Request

```json
{
  "request_id": "REQ-QR-001",
  "data_type": "profile",
  "profile_id": "PROFILE-001",
  "source_language": "fr",
  "target_language": "en",
  "content": {
    "patient_name": "Mohamed Ben Ali",
    "blood_group": "O+",
    "allergies": ["Allergie à la pénicilline"],
    "conditions": ["Hypertension artérielle"]
  }
}
```

### Response `200 OK`

```json
{
  "success": true,
  "request_id": "REQ-QR-001",
  "data_type": "profile",
  "profile_id": "PROFILE-001",
  "source_language": "fr",
  "target_language": "en",
  "confidence": 0.92,
  "source_type": "profile",
  "matched_glossary_terms": ["hypertension artérielle", "allergie à la pénicilline"],
  "translation_skipped": false,
  "processing_time_ms": 143,
  "content": {
    "patient_name": "Mohamed Ben Ali",
    "blood_group": "O+",
    "allergies": ["Penicillin allergy"],
    "conditions": ["Arterial hypertension"]
  }
}
```

> Access control (is this profile public, is the QR code still active) happens **upstream**, in
> the platform backend — this service only translates the `content` it's given.

---

## 7. `GET /languages`

**Response `200 OK`**
```json
{
  "languages": [
    { "code": "fr", "name": "French" },
    { "code": "en", "name": "English" },
    { "code": "ar", "name": "Arabic" },
    { "code": "es", "name": "Spanish" },
    { "code": "de", "name": "German" },
    { "code": "it", "name": "Italian" },
    { "code": "pt", "name": "Portuguese" },
    { "code": "nl", "name": "Dutch" },
    { "code": "tr", "name": "Turkish" },
    { "code": "ru", "name": "Russian" },
    { "code": "zh", "name": "Chinese (Simplified)" },
    { "code": "ja", "name": "Japanese" },
    { "code": "ko", "name": "Korean" },
    { "code": "hi", "name": "Hindi" }
  ]
}
```

Supported language codes: `ar`, `de`, `en`, `es`, `fr`, `hi`, `it`, `ja`, `ko`,
`nl`, `pt`, `ru`, `tr`, and `zh`.

---

## 8. Error format — **Corrected**

```json
{
  "success": false,
  "request_id": "REQ-001",
  "error": {
    "code": "UNSUPPORTED_FILE_TYPE",
    "message": "File type '.docx' is not supported. Accepted types: png, jpg, jpeg, pdf.",
    "details": null
  }
}
```

`success` and `request_id` were **added at the top level** — the original contract only had
`{"error": {...}}`, which doesn't match the cahier §11 example (`{"success": false, "request_id":
"...", "error": {...}}") and, without `request_id`, an error response can't be traced back to the
operation that produced it.

| HTTP status | `code`                       | When it happens                                                     |
|-------------|------------------------------|--------------------------------------------------------------------------|
| 400         | `INVALID_INPUT`              | Empty text, missing required field, malformed request body.               |
| 400         | `EMPTY_STRUCTURED_CONTENT`   | **New.** `/translate/structured` or `/translate/profile` called with an empty `content`. |
| 404         | `TEXT_NOT_FOUND`             | **New (cahier §11: "texte introuvable").** OCR/extraction found no text to translate. |
| 404         | `DOCUMENT_UNREADABLE`        | **New (cahier §11: "document illisible").**                              |
| 413         | `FILE_TOO_LARGE`              | Uploaded file exceeds the 10 MB limit.                                    |
| 415         | `UNSUPPORTED_FILE_TYPE`       | File extension not in the accepted list.                                  |
| 422         | `UNSUPPORTED_LANGUAGE`        | `target_language` (or provided `source_language`) not in `/languages`.    |
| 500         | `OCR_EXTRACTION_FAILED`       | OCR engine crashed or returned no usable text.                            |
| 502         | `TRANSLATION_ENGINE_ERROR`    | Translation model/API failed or returned an invalid response.             |
| 502         | `EXTERNAL_SERVICE_UNAVAILABLE`| **New (cahier §11: "service externe indisponible").** e.g. MS1 or an external OCR/translation API is unreachable. |
| 504         | `TRANSLATION_TIMEOUT`         | Translation took longer than the configured timeout.                      |

Never return a raw stack trace or a generic `500` with no `code`, and never include medical
content in an error `message` (cahier §13: no sensitive data exposed on failure).

---

## 9. Field conventions (apply across all endpoints)

- **Language codes**: always ISO 639-1, lowercase (`fr`, not `FR` or `french`).
- **`source_language` / `target_language`**: **corrected naming**, matches cahier §8 exactly — not `source_lang`/`target_lang`.
- **Confidence scores**: always a float between `0.0` and `1.0`, never a percentage string.
- **Timestamps/durations**: milliseconds as integers.
- **`request_id`**: required on every request, every response (success or error) — must be
  traceable across the whole chain (Réception → Extraction → Traduction → Reconstruction →
  Retour, cahier §12), and must never be regenerated mid-chain.
- **Empty vs. null**: use `null` for "not applicable"; don't send fields that don't apply to that endpoint at all.
- **Text encoding**: UTF-8 throughout; don't strip accented characters during normalization.
- **Logging**: log `request_id`, timestamp, operation type, and status — **never** log medical
  content itself (cahier §12, §13).

---

## 10. Pydantic models (reference mapping)

```python
from typing import Literal

class TranslateTextRequest(BaseModel):
    request_id: str
    data_type: Literal["medical_text"] = "medical_text"
    text: str = Field(..., min_length=1, max_length=5000)
    source_language: str | None = None
    target_language: str

class TranslateResponse(BaseModel):
    success: bool = True
    request_id: str
    data_type: str
    original_text: str
    translated_text: str
    source_language: str
    target_language: str
    source_language_detected: bool
    confidence: float
    source_type: Literal["manual", "ocr", "structured", "profile"]
    matched_glossary_terms: list[str]
    translation_skipped: bool = False
    processing_time_ms: int
    ocr_confidence: float | None = None
    page_count: int | None = None

class TranslateStructuredRequest(BaseModel):
    request_id: str
    data_type: Literal["structured"] = "structured"
    source_language: str
    target_language: str
    content: dict

class TranslateStructuredResponse(BaseModel):
    success: bool = True
    request_id: str
    data_type: str
    source_language: str
    target_language: str
    confidence: float
    source_type: Literal["structured"] = "structured"
    matched_glossary_terms: list[str]
    translation_skipped: bool = False
    processing_time_ms: int
    content: dict

class ErrorResponse(BaseModel):
    success: Literal[False] = False
    request_id: str
    error: dict  # {"code": str, "message": str, "details": str | None}
```

---

## 11. Change log

| Date       | Change                                                                                          |
|------------|-----------------------------------------------------------------------------------------------------|
| —          | Initial contract (v1): `/translate/text`, `/translate/document`, `/health`, `/languages`.           |
| 2026-08-30 | **v2 corrections against cahier des charges** — see full list below.                                |
| 2026-09-04 | Added the currently supported NLLB language codes.                                                   |

---

## 12. Codebase structure (unchanged — reference)

```
medical-translation-service/
├── main.py
├── requirements.txt
├── .env.example
├── .gitignore
├── API_CONTRACT.md
├── README.md
│
├── app/
│   ├── config.py
│   ├── routers/
│   │   ├── health.py
│   │   ├── translate.py         # add /translate/structured and /translate/profile routes here
│   │   └── languages.py
│   ├── services/
│   │   ├── ocr_service.py
│   │   ├── nlp_service.py
│   │   ├── glossary_service.py
│   │   ├── translation_service.py
│   │   └── pipeline.py          # extend with translate_structured() — recursive, structure-preserving
│   ├── schemas/
│   │   ├── translate.py         # add TranslateStructuredRequest/Response, TranslateProfileRequest/Response
│   │   └── errors.py            # add success + request_id fields
│   ├── core/
│   │   ├── exceptions.py        # add TextNotFoundError, DocumentUnreadableError, ExternalServiceUnavailableError
│   │   ├── exception_handlers.py
│   │   └── logging.py           # log request_id + status only, never content
│   ├── data/
│   │   └── medical_glossary.json
│   └── utils/
│       ├── file_validation.py
│       └── text_cleaning.py
│
└── tests/
    ├── conftest.py
    ├── test_health.py
    ├── test_translate_text.py
    ├── test_translate_document.py
    ├── test_translate_structured.py   # new
    ├── test_translate_profile.py      # new
    ├── test_glossary_regression.py
    └── fixtures/
        ├── sample_prescription.png
        └── sample_scan.pdf
```
