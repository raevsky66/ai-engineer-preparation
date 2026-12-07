import numpy as np

X = np.array([
    [100,4,4],
    [100,5,3.5],
    [500,3,3],
    [1000,0,5]
])

print(X)
print(X.shape)
print(f"Количество строк:{X.shape[0]}")
print(f"Количество столбцов:{X.shape[1]}")

#Первую строку целиком.
print(X[0,:])
#Второй столбец целиком
print(X[:,1])
#Элемент на пересечении третьей строки и второго столбца
print(X[2,1])
#возьми первый столбец нашей матрицы X (цены товаров) и увеличь каждую цену на 10%.
print(X[:,0]*1.1)
#прибавь к каждому элементу матрицы X число 10. Выведи результат.
print(X + 10)

discounts = np.array([10, 20, 30])
print(X-discounts)

a = np.array([2, 3, 4])
b = np.array([10, 20, 30])
print(a*b)
print(a@b)

features = np.array([100, 5, 4])

weights = np.array([
    [0.1, 2, 10],
    [0.2, 1, 5],
    [0.05, 3, 2]
])

result = weights @ features
print(result)
print(result.shape)

import numpy as np

X = np.array([
    [10, 4, 5],
    [20, 3, 2]
])
W = np.array([
    [0.1, 0.2],
    [0.5, 0.3],
    [0.7, 0.4]
])

def sigmoid(x):
    return 1/(1+np.exp(-x))

b = np.array([2, 1])
Z = X@W + b
print(Z)
A = sigmoid(Z)
print(A)
