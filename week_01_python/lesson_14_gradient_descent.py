import numpy as np


def predict(X,w,b):
    return X@w+b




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