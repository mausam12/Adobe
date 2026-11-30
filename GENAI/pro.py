import spacy

# Load English model
nlp = spacy.load("en_core_web_sm")

# Process text
doc = nlp("Horse is running.")

# Named entities
for ent in doc.ents:
    print(ent.text, ent.label_)

# POS tagging
for token in doc:
    print(token.text, token.pos_, token.dep_)
