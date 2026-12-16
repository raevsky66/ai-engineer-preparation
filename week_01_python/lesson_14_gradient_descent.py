import numpy as np


def predict(X,w,b):
    return X@w+b

def get_mse(error):
    return np.mean(error**2)

X = np.array([
    [1, 2],
    [2, 1],
    [3, 2],
    [4, 3]
], dtype=float)

y_true = np.array([5, 6, 9, 12], dtype=float)

w = np.zeros(2)
b = 0.0
lr = 0.01

for i in range(1000):
    y_pred = predict(X,w,b)
    error = y_pred - y_true
    mse = get_mse(error)

    grad_b = 2 * np.mean(error)
    grad_w = 2* np.mean(error[:,None]*X, axis =0)

    w = w - lr * grad_w
    b = b - lr * grad_b
  
    y_pred = predict(X,w,b)
    error = y_pred - y_true
    mse = get_mse(error)

    if i in (0, 99, 499, 999):
        print(mse, w, b)

print("Реальные значения:", y_true)
print("Предсказания:", y_pred)
print("MSE:", mse)
print("Веса:", w)
print("Смещение:", b)