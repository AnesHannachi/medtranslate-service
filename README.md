# MedTranslate Service

FastAPI backend for the MedTranslate project.

## Requirements

* Windows
* Git
* Python
* [uv](https://docs.astral.sh/uv/)

## Setup

### 1. Clone the project

```powershell
git clone https://github.com/AnesHannachi/medtranslate-service.git
cd medtranslate-service
```

### 2. Install uv

Open PowerShell and run:

```powershell
irm https://astral.sh/uv/install.ps1 | iex
```

Restart PowerShell, then verify:

```powershell
uv --version
```

### 3. Install dependencies

From the project folder:

```powershell
uv sync
```

This will create the virtual environment and install the dependencies defined by the project.

### 4. Environment variables

If the project requires environment variables, create a `.env` file in the project root and add the required values.

### 5. Run the API

```powershell
uv run fastapi dev
```

If the entry point must be specified:

```powershell
uv run fastapi dev main.py
```

The API will be available at:

```text
http://127.0.0.1:8000
```

API documentation:

```text
http://127.0.0.1:8000/docs
```

## Useful commands

```powershell
uv sync                    # Install/update dependencies
uv add <package>           # Add a dependency
uv remove <package>        # Remove a dependency
uv run fastapi dev         # Start the development server
```

> You don't need to manually activate `.venv` when using `uv run`.
