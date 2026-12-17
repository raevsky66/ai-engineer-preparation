import numpy as np


def sigmoid(z):
    return 1/(1+np.exp(-z))

def bce(y, p):
    return np.mean(-(y*np.log(p)+(1-y)*np.log(1-p)))

X = np.array([
    [0, 0],
    [0, 1],
    [1, 0],
    [1, 1]
], dtype=float)

#y_true = np.array([0, 0, 0, 1], dtype=float)
y_true = np.array([0, 1, 1, 0], dtype=float)
w = np.zeros(2)
b = 0
lr = 0.1

for i in range(10000):
    z = X @ w + b

    y_pred = sigmoid(z)
    #print(y_pred)
    #y_pred = np.array([0.1, 0.1, 0.1, 0.9])
    #loss = bce(y_true,y_pred)
    #print(loss)
    error = y_pred - y_true

    grad_b = np.mean(error)
    grad_w = X.T @ error / len(y_true)

    #print("Ошибка:", error)
    #print("Градиенты весов:", grad_w)
    #print("Градиент смещения:", grad_b)

    w = w - lr * grad_w
    b = b - lr * grad_b

print("Итоговые веса:", w)
print("Итоговое смещение:", b)

z = X @ w + b
y_pred = sigmoid(z)

print("Вероятности:", y_pred)
print("Предсказанные классы:", (y_pred >= 0.5).astype(int))
print("Итоговая ошибка:", bce(y_true, y_pred))