import requests

url = "https://jsonplaceholder.typicode.com/todos/1"


try:
    response = requests.get(url,timeout=1)
    response.raise_for_status()
except requests.HTTPError as e:
    print (f"http error: {e.response.status_code}")  
except requests.ConnectionError:
    print ("Ошибка соединения")
except requests.Timeout:
    print ("Ошибка по таймауту")

print(response.status_code)
print(response.text)

data = response.json()

print(type(data))
print(data)
print(data["title"])
print(data["completed"])
if data["completed"]:
    print("Task completed")
else:
    print("Task NOT completed")        