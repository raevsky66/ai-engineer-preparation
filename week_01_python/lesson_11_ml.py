import numpy as np
from sklearn.linear_model import LinearRegression
from sklearn.model_selection import train_test_split
from sklearn.metrics import mean_absolute_error
from sklearn.metrics import r2_score

# Опыт работы в годах
X = np.array([[1], [2], [3], [4], [5], [6]])

# Зарплата в тысячах шекелей
y = np.array([7, 8, 9, 11, 12, 14])

model = LinearRegression()
model.fit(X,y)
# print(model.predict([[4.5]]))
# print(model.predict([[6]]))

# print(model.coef_)
# print(model.intercept_)

# print(model.predict([[0]]))

# print(model.predict(X))

X_train,X_test,y_train, y_test = train_test_split(X,y, test_size=0.2,random_state=42)

print(X_train,X_test,y_train,y_test)

model2 = LinearRegression();
model2.fit(X_train, y_train)
print(model2.predict(X_test), y_test)

print(mean_absolute_error(y_test,model2.predict(X_test)))
print(r2_score(y_test,model2.predict(X_test)))