#Урок 5. Модули и организация Python-кода

# print("Начало программы")

# import math as m
# from math import sqrt,pi,ceil,floor

# #from calculator import add
# #from calculator import multiply as умножить
# from calculator.operations import add as сложимть,multiply as умножить
from calculator import multiply,add


# print(add(10, 5))
# print(умножить(10, 5))

# print(m.sqrt(144))
# print(m.pi)
# print(m.ceil(7.3))
# print(m.floor(7.8))

# print(sqrt(144))
# print(pi)
# print(ceil(7.3))
# print(floor(7.8))
#print("Вызов функции")
#print(calculator.add(10, 5))

#print(calculator.subtract(10, 5))
#print(calculator.multiply(10, 5))

#print("Конец программы")

print(add(10, 5))
print(multiply(10, 5))
try:
    print(add("10", 5))
except TypeError as e:
    print(f"Ошибка: {e}")

try:
    print(multiply(True, 5))
except TypeError as e:
    print(f"Ошибка: {e}")