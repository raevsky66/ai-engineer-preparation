 # Урок 3. Исключения try-except
def safe_divide(a, b):
    try:
        res = a/b
    except (ZeroDivisionError, TypeError):
        return None
    else:
        return res
    finally:
        print("operation accomplished")
    
#print(safe_divide(10, 2))      # 5.0
#print(safe_divide(10, 0))      # None
#print(safe_divide(10, "abc"))  # None

def validate_age(age):
    if age < 0:
        raise ValueError("Возраст не может быть отрицательным")
    return True

#print(validate_age(-5))  # ValueError    
#print(validate_age(0))   # True
#print(validate_age(25))  # True

def validate_number(number):
    if isinstance(number, bool) or not isinstance(number, (int,float)):
        raise TypeError("Ожидается число")
    
    if number < 0:
        raise ValueError("Число не может быть отрицательным")
    
    return number

#print(validate_number(10))      # 10
#print(validate_number(10.5))    # 10.5
#try:
#    print(validate_number(-5))      # ValueError
#except ValueError as error:
#    print(f"Некорректный возраст: {error}")     
#print("Программа продолжает работу")
#print(validate_number("hello")) # TypeError
#print(validate_number(True))    # TypeError

def calculate_average_checked(numbers):
    if len(numbers) == 0:
        raise ValueError("Список пуст")

    for num in numbers:
        if isinstance(num, bool) or not isinstance(num, (int,float)):
            raise TypeError("В списке должны быть только числа")

    return sum(numbers)/len(numbers)    


# test_data = [
#     [10, 20, 30],
#     [],
#     [10, "20", 30],
#     [10, True, 30]
# ]

# for data in test_data:
#     try:
#         result = calculate_average_checked(data)
#         print(f"Среднее: {result}")
#     except (ValueError, TypeError) as error:
#         print(f"Ошибка: {error}")

# print("Программа завершена")

def get_user_age(users, user_id):
    if not user_id in users:
        raise KeyError("Пользователь не найден")

    age = users[user_id]["age"]
    if age < 0:
        raise ValueError("Некорректный возраст")
    return age

users = {
    1: {"name": "Иван", "age": 25},
    2: {"name": "Анна", "age": -5}
}

users = {
    1: {"name": "Иван", "age": 25},
    2: {"name": "Анна", "age": -5},
    3: {"name": "Петр"}
}

for k in users:
    try:
        print(f"Возраст: {get_user_age(users, k)}") 
    except KeyError as e:
       print(f"{type(e)}: {str(e)}")
    except ValueError as e:
       print(f"{type(e)}: {str(e)}")
  
               

