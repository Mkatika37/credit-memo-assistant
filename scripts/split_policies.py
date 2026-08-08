import os
import re

doc_path = "credit-memo-docs/POLICY.md"
out_dir = "data/policies"
os.makedirs(out_dir, exist_ok=True)

with open(doc_path, "r", encoding="utf-8") as f:
    text = f.read()

# Pattern to find policy blocks like **LEND-001 — ...**
pattern = r"\*\*(LEND-\d{3}) — (.*?)\*\*(.*?)(?=\*\*LEND-\d{3} —|$)"
matches = re.findall(pattern, text, re.DOTALL)

for match in matches:
    policy_id = match[0]
    title = match[1].strip()
    body = match[2].strip()
    
    content = f"{policy_id} — {title}\n{body}"
    with open(f"{out_dir}/{policy_id}.txt", "w", encoding="utf-8") as f:
        f.write(content)
        
print(f"Split {len(matches)} policies into {out_dir}")
