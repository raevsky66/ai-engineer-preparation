import numpy as np

X = np.array([
    [50, 2],
    [70, 3],
    [100, 4]
])

y_true = np.array([5, 7, 10])

w = np.array([0.05, 1.0])
b = 0.0
learning_rate = 0.0001
#print(X.shape)
#print(w.shape)
for i in range(1000):
    predict = X@w + b
    error = predict-y_true
    mse = np.mean(error**2)
    grad_b = 2 * np.mean(error)
    grad_w = np.array([2 * np.mean(error*X[:,0]),2 * np.mean(error*X[:,1])])

    w = w - learning_rate * grad_w
    b = b - learning_rate * grad_b
    if i == 0 or (i + 1) % 100 == 0:
        print(f"Итерация {i+1}: MSE={mse}, w={w}, b={b}")

X_scaled = X.copy()
X_scaled = X.astype(float)
X_scaled = (X - X.mean(axis=0)) / X.std(axis=0)

print(X_scaled)
w_scaled = np.array([5.0, 1.0])
b_scaled = 0.0


learning_rate = 0.01
predict_scaled = X_scaled @ w_scaled + b_scaled
print(predict_scaled)

for i in range(1000):
    predict = X_scaled@w_scaled + b_scaled
    error = predict-y_true
    mse = np.mean(error**2)
    grad_b = 2 * np.mean(error)
    grad_w = np.array([2 * np.mean(error*X_scaled[:,0]),2 * np.mean(error*X_scaled[:,1])])

    w_scaled = w_scaled - learning_rate * grad_w
    b_scaled = b_scaled - learning_rate * grad_b
    if i == 0 or i==999:
        print(f"Итерация {i+1}: MSE={mse}, w={w_scaled}, b={b_scaled}")
predict = X_scaled @ w_scaled + b_scaled
print("Финальные предсказания:", predict)
print("Финальный MSE:", np.mean((predict - y_true)**2)) 