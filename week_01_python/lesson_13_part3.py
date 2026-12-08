import numpy as np


def predict(x,w,b):
    return x*w + b 


X = np.array([1.0, 2.0, 3.0])
y_true = np.array([2.0, 4.0, 6.0])

w = 0.5
b = 0.0

for i in range(100):
    prediction = predict(X,w,b)
    #print(prediction)
    errors = y_true - prediction
   # print(errors)

    mse = np.mean(errors**2)
    #print(f"mse: {mse}")
    grad_b = -2 * np.mean(errors)
    grad_w = -2 * np.mean(errors * X)
    #print(f"Gradients: {grad_w,grad_b}")

    learning_rate = 0.01
    w = w - learning_rate * grad_w
    b = b - learning_rate * grad_b
    if (i + 1) % 10 == 0:
        print(f"Итерация {i+1}: MSE={mse}, w={w}, b={b}")

print(f"Итоговые параметры: w={w}, b={b}")