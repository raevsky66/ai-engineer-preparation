import numpy as np

def sigmoid(z):
    return 1/(1+np.exp(-z))

    
X = np.array([
    [0, 0],
    [0, 1],
    [1, 0],
    [1, 1]
], dtype=float)

y_true = np.array([0, 0, 0, 1], dtype=float)
w = np.zeros(2);
b = 0
z = X @ w + b
y_pred = sigmoid(z)
print(y_pred)
