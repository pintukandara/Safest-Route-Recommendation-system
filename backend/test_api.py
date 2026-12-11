import os
from dotenv import load_dotenv
import requests
load_dotenv()

api_key = os.getenv("HERE_API_KEY")

url = "https://geocode.search.hereapi.com/v1/geocode"

params = {
    "q":"Chicago,Illinois, USA",
    "apiKey":api_key,


}

response = requests.get(url,params=params,timeout=15)
print(response.status_code)
response.raise_for_status()

data = response.json()
print(data)