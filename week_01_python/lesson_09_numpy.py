import numpy as np

sales = np.array([100, 150, 200, 120, 180])

sales_with_bonus = sales * 1.1

# print(sales_with_bonus)

# print(sales.ndim)
# print(sales.shape)
# print(sales.size)
# print(sales.dtype)

sales = np.array([
    [100, 150, 200, 2],
    [100, 150, 200, 3],
    [80, 120, 160,1]
])

# print(sales)
# print("Размерность:", sales.ndim)
# print("Форма:", sales.shape)
# print("Всего элементов:", sales.size)
# print(sales[0, 0])  # первая строка, первый столбец
# print(sales[1, 2])  # вторая строка, третий столбец
# print(sales[0,:])     # вся первая строка
# print(sales[:, 1])  # второй столбец целиком

# print(sales[0])
# print(sales[:, 1])
# print(sales[2, 3])

print(sales * 1.2)       # увеличить на 20%
print(sales > 120)       # проверить условие
print(sales[sales > 120]) # выбрать продажи больше 120
print(sales.sum())       # сумма
print(sales.mean())      # среднее
print(sales.max())       # максимум
print(sales.min())       # минимум

prices = np.array([1200, 3500, 800, 2400, 5000, 1500])
print(prices[prices > 2000])
print(prices*1.15)
print(prices.mean()) 
print(prices.max()) 

sales = np.array([
    [100, 150, 200],
    [80, 120, 160]
])

print(sales.sum(axis=0))
print(sales.sum(axis=1))