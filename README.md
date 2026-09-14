# MedTranslate Service (MS2)

Microservice de traduction médicale basé sur **FastAPI** et **NLLB-200**.
Ce service expose des APIs pour traduire du texte brut, des objets JSON imbriqués (données structurées) et des profils médicaux (issus de QR Codes) tout en préservant le format et les données non traduisibles (codes ICD-10, dosages, dates).

## Prérequis

* Windows / Linux / macOS
* Python 3.12+
* [uv](https://docs.astral.sh/uv/) (Gestionnaire de paquets ultrarapide)

## ⚠️ Premier lancement (Important)

Au tout **premier appel** de traduction, le modèle de machine learning NLLB (~2.5 Go) est automatiquement téléchargé et mis en cache localement par la librairie `transformers`. 
**Cela peut prendre plusieurs minutes** selon votre connexion internet. L'API semblera bloquée pendant ce temps. Les appels suivants seront quasi instantanés.

## Installation et démarrage

### 1. Cloner le projet

```powershell
git clone https://github.com/AnesHannachi/medtranslate-service.git
cd medtranslate-service
```

### 2. Installer les dépendances et démarrer

```powershell
# Installation (crée le .venv automatiquement)
uv sync

# Lancement du serveur de développement (port 8000)
uv run fastapi dev
```

La documentation interactive de l'API (Swagger UI) est disponible sur : **http://127.0.0.1:8000/docs**

## Configuration (Sécurité)

L'API peut être protégée par une clé secrète (désactivée par défaut). Pour l'activer, créez un fichier `.env` à la racine :

```ini
# .env
AUTH_ENABLED=true
API_KEY=votre-cle-secrete-super-longue
```

Si activé, chaque requête devra inclure le header `X-API-Key: votre-cle-secrete-super-longue`.

## Exemples d'utilisation (Endpoints)

L'API utilise un format d'erreur unifié. Toutes les réponses incluent `success` (booléen) et `request_id`.

### 1. Check de santé (`GET /health`)

S'assure que le service HTTP tourne.

**Requête :**
```bash
curl http://127.0.0.1:8000/health
```

**Réponse (200 OK) :**
```json
{
  "status": "ok",
  "version": "0.1.0"
}
```

### 2. Traduction de texte brut (`POST /api/v1/translate/text`)

**Requête :**
```bash
curl -X POST "http://127.0.0.1:8000/api/v1/translate/text" \
  -H "Content-Type: application/json" \
  -d '{
    "request_id": "REQ-001",
    "text": "Le patient présente une hypertension artérielle sévère.",
    "source_language": "fr",
    "target_language": "en"
  }'
```

**Réponse (200 OK) :**
```json
{
  "success": true,
  "request_id": "REQ-001",
  "data_type": "medical_text",
  "original_text": "Le patient présente une hypertension artérielle sévère.",
  "translated_text": "The patient has severe arterial hypertension.",
  "source_language": "fr",
  "target_language": "en",
  "source_language_detected": false,
  "confidence": 0.89,
  "source_type": "manual",
  "matched_glossary_terms": ["hypertension artérielle"],
  "translation_skipped": false,
  "processing_time_ms": 420
}
```

### 3. Traduction de JSON structuré (`POST /api/v1/translate/structured`)

Préserve la structure JSON. Les clés non médicales (noms) et les valeurs contenant des nombres/unités (ex: "5 mg") **ne sont jamais traduites**.

**Requête :**
```bash
curl -X POST "http://127.0.0.1:8000/api/v1/translate/structured" \
  -H "Content-Type: application/json" \
  -d '{
    "request_id": "REQ-002",
    "data_type": "structured",
    "source_language": "fr",
    "target_language": "en",
    "content": {
        "patient": {
            "name": "Ahmed",
            "diagnosis": "diabète de type 2",
            "treatment": "5 mg",
            "admission_date": "2024-06-15"
        }
    }
  }'
```

**Réponse (200 OK) :**
```json
{
  "success": true,
  "request_id": "REQ-002",
  "data_type": "structured",
  "source_language": "fr",
  "target_language": "en",
  "confidence": 0.95,
  "source_type": "structured",
  "matched_glossary_terms": ["diabète"],
  "translation_skipped": false,
  "processing_time_ms": 312,
  "content": {
    "patient": {
      "name": "Ahmed",
      "diagnosis": "Type 2 diabetes",
      "treatment": "5 mg",
      "admission_date": "2024-06-15"
    }
  }
}
```

## Codes d'erreur

En cas d'échec, le corps de la réponse inclut toujours un bloc `error` détaillé :

| Code HTTP | `error.code` | Signification |
|---|---|---|
| `400` | `INVALID_INPUT` | Champ manquant, structure invalide ou contenu vide |
| `401` | `UNAUTHORIZED` | Clé API manquante ou incorrecte (si `AUTH_ENABLED=true`) |
| `422` | `UNSUPPORTED_LANGUAGE` | Langue source ou cible non supportée par NLLB-200 |
| `502` | `TRANSLATION_ENGINE_ERROR` | Échec interne du moteur de traduction |

**Exemple d'erreur (Langue non supportée - 422) :**
```bash
curl -X POST "http://127.0.0.1:8000/api/v1/translate/text" \
  -H "Content-Type: application/json" \
  -d '{"request_id": "ERR-01", "text": "test", "target_language": "xx"}'
```
**Réponse :**
```json
{
  "success": false,
  "request_id": "ERR-01",
  "error": {
    "code": "UNSUPPORTED_LANGUAGE",
    "message": "Unsupported language pair: fr -> xx",
    "details": null
  }
}
```

## Suite de tests

Le projet inclut une suite complète de tests unitaires et d'intégration.
```powershell
uv run pytest -v --tb=short
```
