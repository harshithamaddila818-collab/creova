import os
import requests
from dotenv import load_dotenv

load_dotenv()

API_KEY = os.getenv("PUBLORA_API_KEY")

url = "https://api.publora.com/api/v1/platform-connections"

response = requests.get(
    url,
    headers={"x-publora-key": API_KEY},
    timeout=20
)

print("Status:", response.status_code)
print("Success:", response.json().get("success"))