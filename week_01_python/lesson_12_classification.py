import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import train_test_split
from sklearn.metrics import accuracy_score


# Часы подготовки
X = np.array([[1], [2], [2.5], [3], [3.5],
              [4], [5], [6], [7], [8]])

# Результат экзамена: 0 - не сдал, 1 - сдал
y = np.array([0, 0, 0, 0, 0, 1, 1, 1, 1, 1])

model = LogisticRegression()
model.fit(X, y)

# print(model.predict([[3],[100]]))
# print(model.predict_proba([[3],[8]]))

# print(model.classes_)
# print(model.coef_)
# print(model.intercept_)

# print(model.predict_proba(X))
# print(model.predict(X))

X_train, X_test, y_train, y_test = train_test_split(
    X, y, test_size=0.3, random_state=42
)

model_test = LogisticRegression()
model_test.fit(X_train, y_train)

predictions = model_test.predict(X_test)

print("Фактические результаты:", y_test)
print("Предсказания модели:", predictions)
print("Accuracy:", accuracy_score(y_test, predictions))