import unittest

from app.services.glossary_service import match_terms, protect_terms, restore_terms


class GlossaryMatchingTests(unittest.TestCase):
    def test_medical_terms_are_detected(self) -> None:
        cases = [
            ("The patient has diabetes.", "diabetes"),
            ("Cancer screening is planned.", "cancer"),
            ("The inflammation is severe.", "inflammation"),
            ("This syndrome requires monitoring.", "syndrome"),
            ("The patient reports colic.", "colic"),
            ("A fistula was observed.", "fistula"),
            ("The cyst is benign.", "cyst"),
            ("Paralysis occurred after the stroke.", "paralysis"),
            ("The hernia needs surgery.", "hernia"),
            ("The patient has hypothermia.", "hypothermia"),
            ("Rehabilitation starts tomorrow.", "rehabilitation"),
            ("Catheterization was successful.", "catheterization"),
            ("Thoracentesis was performed.", "thoracentesis"),
            ("The diagnosis is metastasis.", "metastasis"),
            ("She has an acute abdomen.", "acute abdomen"),
            ("This is a chronic condition.", "chronic condition"),
            ("The seizure lasted two minutes.", "seizure"),
            ("A bone marrow failure was diagnosed.", "bone marrow failure"),
            # Fuzzy matching tests (typos/variations)
            ("The patient has hypertenssion.", "hypertension"),
            ("She is suffering from a fistla.", "fistula"),
            ("Patient has diabtes.", "diabetes"),
            ("The inflamation is severe.", "inflammation"),
        ]

        for text, expected in cases:
            with self.subTest(text=text):
                self.assertIn(expected, match_terms(text, "en", "fr"))

    def test_no_match_returns_an_empty_list(self) -> None:
        self.assertEqual(match_terms("The weather is pleasant today.", "en", "fr"), [])

    def test_substrings_do_not_match(self) -> None:
        self.assertEqual(match_terms("The cancerous sample was discarded.", "en", "fr"), [])

    def test_terms_without_a_target_translation_are_not_returned(self) -> None:
        self.assertEqual(match_terms("This is a diabetes case.", "en", "ar"), [])

    def test_protect_then_restore_uses_validated_glossary_translation(self) -> None:
        protected = protect_terms("A fistula and cancer were found.", "en", "ar")

        self.assertEqual(protected.matched_terms, ["fistula", "cancer"])
        self.assertNotIn("fistula", protected.masked_text)
        self.assertNotIn("cancer", protected.masked_text)
        self.assertIn("MEDTERM0X", protected.masked_text)
        translated = restore_terms(
            f"وجد الطبيب {protected.masked_text}", protected.replacements
        )
        self.assertIn("ناسور", translated)
