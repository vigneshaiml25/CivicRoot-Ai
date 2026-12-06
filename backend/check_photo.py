"""Shows what the AI thinks of ONE photo. Run from the backend folder:
    python check_photo.py "C:\\path\\to\\photo.jpg"
"""
import sys
from PIL import Image
from app.services import grievance_ai as g
from app.services import ml

if len(sys.argv) < 2:
    sys.exit('Usage: python check_photo.py "C:\\path\\to\\photo.jpg"')
if not g._clip():
    sys.exit("CLIP is not loaded")
img = Image.open(sys.argv[1]).convert("RGB")
civic = [(k, f"a photo of a {c['label']}") for k, c in g.CATEGORIES.items() if k != ml.OTHER]
civic.append(("damaged road / public place", "a photo of a damaged road, street or public place outdoors"))
junk = [(p, p) for p in ml.JUNK_PROMPTS]
allp = civic + junk
probs = g._text_probs(img, [p for _, p in allp])
rows = sorted(zip([n for n, _ in allp], probs), key=lambda x: -x[1])
print("\nTop guesses for this photo:")
for n, p in rows[:6]:
    print(f"  {p:5.0%}  {n}")
j = sum(probs[len(civic):])
print(f"\nTotal 'not a civic problem' score: {j:.0%}  (flagged when above {ml.JUNK_REJECT_PROB:.0%})")
print("Result:", "FLAGGED" if j >= ml.JUNK_REJECT_PROB else "OK")
