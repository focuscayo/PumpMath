import json
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import urlopen

SOURCE = "https://www.motorist.sg/petrol-prices"

with urlopen(SOURCE, timeout=20) as response:
    html = response.read().decode("utf-8")

prices = []
for row in re.findall(r"<tr\b[^>]*>(.*?)</tr>", html, re.S):
    cells = re.findall(r"<td\b([^>]*)>(.*?)</td>", row, re.S)
    if not cells or re.sub(r"<[^>]+>", "", cells[0][1]).strip() != "95":
        continue
    for attrs, value in cells[1:]:
        if re.search(r"""\bclass=["'][^"']*\besso\b[^"']*["']""", attrs):
            match = re.fullmatch(r"\s*\$([0-9]+\.[0-9]{2})\s*", value)
            if match:
                prices.append(float(match[1]))

if len(prices) != 1 or not 0 < prices[0] < 20:
    raise SystemExit("Could not identify exactly one valid Esso 95 pump price")

data = {"pricePerLitre": prices[0], "checkedAt": datetime.now(timezone.utc).isoformat(), "source": SOURCE}
Path("price.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
print(json.dumps(data))
