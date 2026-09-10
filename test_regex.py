import regex

text = "The patient has a bad hypertenssion and some alergie to pollen."
source_term1 = "hypertension"
source_term2 = "allergie"

pattern1 = regex.compile(r"(?b)(?<!\w)(?:" + regex.escape(source_term1) + r"){e<=2}(?!\w)", regex.IGNORECASE)
for m in pattern1.finditer(text):
    print(f"Match 1: {m.group(0)} at {m.start()}-{m.end()}")

pattern2 = regex.compile(r"(?b)(?<!\w)(?:" + regex.escape(source_term2) + r"){e<=1}(?!\w)", regex.IGNORECASE)
for m in pattern2.finditer(text):
    print(f"Match 2: {m.group(0)} at {m.start()}-{m.end()}")
