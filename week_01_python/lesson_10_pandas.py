import pandas as pd
import numpy as np

data = {
    "product": ["Laptop", "Monitor", "Keyboard", "Mouse"],
    "price": [3500, 1200, 250, 100],
    "quantity": [2, 5, 10, 20]
}

df = pd.DataFrame(data)

#print(df)
# print(type(df))
# print(df.shape)

#print(df["price"])
#print(df[["product","quantity"]])
#print(df.iloc[0])
#print(df.iloc[2]["price"])
#print(df.iloc[1]["price"])
#print(df.loc[1,"price"])
# print(df[df["quantity"] >= 10])
# print(df[(df["quantity"] < 10)&(df["price"] > 200)])
# print(df[(df["quantity"] > 10)|(df["price"] < 300)])

df["total"] = df["price"] * df["quantity"]
# print(df)
# print(df["total"].sum())
# print(df["total"].mean())
# print(df["total"].min())

df["category"] = ["Electronics","Electronics",'Accessories','Accessories']
df["category"] = np.where(
    df["product"].isin(["Laptop", "Monitor"]),
    "Electronics",
    "Accessories"
)
# print(df)
# print(df.groupby("category")["total"].sum())

# print(df.groupby("category")["total"].agg(["sum", "mean", "count"]))

# print(df.sort_values("total", ascending=False))

data = {
    "product": ["Laptop", "Monitor", "Keyboard", "Mouse"],
    "price": [3500, 1200, None, 100],
    "quantity": [2, 5, 10, None]
}

df_test = pd.DataFrame(data)
#print(df_test)
# print(df_test.isna())
# print(df_test.isna().sum())
#df_test["price"] = df_test["price"].fillna(df_test["price"].mean())
df_test["price"] = df_test["price"].fillna(df_test["price"].median())
#print(df_test)

df_csv = pd.read_csv("week_01_python/products.csv",skipinitialspace=True)
print(df_csv)
#print(df_csv.info())
#print(df_csv.describe())
#print(df_csv.describe(include="all"))

print(df_csv.isna().sum())
df_csv["price"] = df_csv["price"].fillna(df_csv["price"].median())
print(df_csv)
print(df_csv.isna().sum())
