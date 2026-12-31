import requests
from core.config import config

url = "https://api.publora.com/api/v1/platform-connections"

response = requests.get(
    url,
    headers={"x-publora-key": config.PUBLORA_API_KEY},
    timeout=20
)

print("HTTP Status:", response.status_code)

try:
    data = response.json()
    print("Success:", data.get("success"))
    print("Error:", data.get("error") or data.get("message", "None"))
except Exception:
    print("Response:", response.text[:200])
    print("Full response:",data)