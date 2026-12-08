import numpy as np


def predict(x,w,b):
    return x*w + b 

def loss(prediction, y):
    return (prediction-y)*(prediction-y)

   
x = 2.0       # входной признак
w = 0.5       # вес
b = 0.0       # bias
y_true = 3.0  # правильный ответ
learning_rate = 0.01

for i in range(100):
    prediction = predict(x,w,b)
    # print(prediction)
    # print(loss(prediction,y_true))

    grad_w = 2 * (prediction - y_true) * x
    grad_b = 2 * (prediction - y_true)
    # print(grad_w)
    # print(grad_b)



    w = w - learning_rate*grad_w
    b = b - learning_rate*grad_b

   

    #проверить, действительно ли ошибка уменьшилась
    prediction_new = predict(x,w,b)
    #print(f"предсказания: {prediction, prediction_new}")
    if not np.isfinite(loss(prediction_new, y_true)):
        print("Ошибка: обучение расходится")
        break
    
    if (i + 1) % 10 == 0:
        print(w,b)
        print(f"значения функции потерь: {loss(prediction,y_true), loss(prediction_new,y_true)}")



