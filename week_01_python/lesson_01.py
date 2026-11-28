def calculate_revenue(sales, tax=0):
    result = {}
    for sale in sales:
        product = sale["product"]
        quantity = sale["quantity"]
        price = sale["price"]

        revenue = quantity * price * (1 + tax)
        result[product] = result.get(product, 0) + revenue;

    return result

def calculate_average(*numbers):
    if len(numbers) == 0:
        return 0
    return sum(numbers) / len(numbers)

def calculate_price(price, discount=0, tax=0):
    return price *(1-discount) * (1 + tax)

def create_product(name, price, **kwargs):
    descriprin_dict = {}
    descriprin_dict["name"] = name
    descriprin_dict['price'] = price
    
    for key, value in kwargs.items():
        descriprin_dict[key] = value
    
    return descriprin_dict

def calculate(operation, *numbers, **options):
    if len(numbers) == 0:
      return None  
    for num in numbers:
        if isinstance(num, bool) or not isinstance(num, (int, float)):
            return None

    if operation == "sum":
        result = sum(numbers)
    elif operation == "multiply":
        result = 1
        for num in numbers:
            result *= num  
    elif operation == 'average':
        result = calculate_average(*numbers)
    else:
        return None   
  
    if "round_digits" in options:
        result = round(result, options["round_digits"])              

    return result

      

sales = [
    {"product": "Ноутбук", "quantity": 2, "price": 50000},
    {"product": "Монитор", "quantity": 3, "price": 15000},
    {"product": "Ноутбук", "quantity": 1, "price": 50000}
]
#print(calculate_revenue(sales))
#print(calculate_revenue(sales, tax=0.2))
#print(calculate_price(1000, discount=0.1, tax=0.2))

product = create_product(
    "Ноутбук",
    50000,
    brand="Lenovo",
    color="Black",
    warranty=2
)

#print(product)

#print(calculate("sum", 10.123, 20.456, 30.789, round_digits=2)) # 61.37

#print(calculate("multiply", 2, 3, 4.)) # 24
# print(calculate("average", 10, 20, 30))  # 20.0
# print(calculate("average", 5, 10))      # 7.5
# print(calculate("sum", 10, 20, 30))
# print(calculate("multiply", 2, 3, 4))
# print(calculate("average", 10, 20, 30))
# print(calculate("average", 10, 20, 30, round_digits=1))
# print(calculate("unknown", 10, 20))
#calculate("sum", 10, "20", 30)
print(calculate("sum", 10, "20", 30))
print(calculate("sum", 10, 20.5, 30))
print(calculate("sum", 10, True, 30))
print(calculate("multiply", 2, "3", 4))
print(calculate("average", 1, 2, 3, round_digits=2))
print(calculate("sum", 10, 20, round_digits=0))