import json

json_text = '''
{
    "name": "Laptop",
    "price": 3500,
    "quantity": 2,
    "available": true
}
'''

item = json.loads(json_text)

print(item["name"])
print(item["price"])
print(item["price"]*item["quantity"])
print(type(item))

item["manufacturer"] = "Lenovo"

json_text = json.dumps(item)
print(json_text)
print(type(json_text))

with open("product.json", "w", encoding="utf-8") as file:
    json.dump(item, file, ensure_ascii=False, indent=4)

with open("product.json", "r", encoding="utf-8") as file:
    loaded_item = json.load(file)

print(loaded_item)
print(loaded_item["name"])
print(type(loaded_item))


user = {
    "user": {
        "name": "Dmitry",
        "age": 44
    },
    "orders": [
        {
            "product": "Laptop",
            "price": 3500
        },
        {
            "product": "Monitor",
            "price": 1200
        }
    ]
}

with open("user.json","w") as file:
    json.dump(user, file, indent=4)

with open("user.json","r") as file:
    user = json.load(file)

print(user["user"]["name"])

cost = 0
for item in user["orders"]:
    cost += item["price"]
    print(item["product"])

print(cost)
