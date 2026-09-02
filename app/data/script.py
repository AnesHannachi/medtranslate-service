import json
import time
import urllib.parse
import urllib.request

# 10 Expanded Medical Domains
DOMAINS = {
    "Diseases & Disorders": "wd:Q12136",
    "Pharmaceutical Products": "wd:Q12140",
    "Medications & Drugs": "wd:Q8386",
    "Symptoms": "wd:Q169170",
    "Clinical Signs": "wd:Q12156",
    "Anatomy & Body Parts": "wd:Q7172",
    "Anatomical Structures": "wd:Q4936952",
    "Medical Procedures": "wd:Q796194",
    "Diagnostic Tests": "wd:Q900989",
    "Pathogens & Viruses": "wd:Q10876",
}

# Target translation languages
LANGUAGES = ["fr", "ar", "es", "de", "it"]
ENDPOINT = "https://query.wikidata.org/sparql"
PAGE_SIZE = 5000  # Fetch in chunks to bypass API query limits
glossary = {}


def fetch_page(qid, offset):
    optional_clauses = "\n".join(
        [
            f'OPTIONAL {{ ?item rdfs:label ?label_{lang} FILTER(LANG(?label_{lang}) = "{lang}") }}'
            for lang in LANGUAGES
        ]
    )
    select_vars = " ".join([f"?label_{lang}" for lang in LANGUAGES])

    query = f"""
    SELECT ?label_en {select_vars} WHERE {{
      ?item wdt:P31|wdt:P279 {qid} .
      ?item rdfs:label ?label_en FILTER(LANG(?label_en) = "en") .
      {optional_clauses}
    }}
    LIMIT {PAGE_SIZE} OFFSET {offset}
    """

    params = urllib.parse.urlencode({"query": query, "format": "json"})
    url = f"{ENDPOINT}?{params}"
    req = urllib.request.Request(
        url, headers={"User-Agent": "MassiveMedicalGlossary/2.0"}
    )

    with urllib.request.urlopen(req) as response:
        data = json.loads(response.read().decode("utf-8"))
        return data["results"]["bindings"]


# Main extraction loop across all categories with pagination
for category, qid in DOMAINS.items():
    print(f"\n--- Extracting {category} ---")
    offset = 0

    while True:
        try:
            print(f"Fetching records {offset} to {offset + PAGE_SIZE}...")
            bindings = fetch_page(qid, offset)

            if not bindings:
                print(f"Finished {category}.")
                break  # No more items left in this category

            for row in bindings:
                en_term = row["label_en"]["value"].strip().lower()

                # Filter out pure numbers or single-character noise
                if len(en_term) < 2 or en_term.isdigit():
                    continue

                if en_term not in glossary:
                    glossary[en_term] = {}

                for lang in LANGUAGES:
                    var_name = f"label_{lang}"
                    if var_name in row:
                        glossary[en_term][lang] = row[var_name]["value"].strip()

            offset += PAGE_SIZE
            time.sleep(1.5)  # Pause to prevent Wikidata IP throttling

        except Exception as e:
            print(f"Warning: Chunk failed at offset {offset} ({e}). Retrying...")
            time.sleep(3)

# Save the final massive dataset
with open("medical_glossary.json", "w", encoding="utf-8") as f:
    json.dump(glossary, f, ensure_ascii=False, indent=2)

print(
    f"\nDone! Successfully generated 'medical_glossary.json' with {len(glossary):,} medical terms."
)