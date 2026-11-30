class Product:
    currency = "NIS"
    def __init__(self, name, price):
        self.name = name
        self.price = price
    def get_total_price(self, quantity):
        return self.price * quantity   
    def set_price(self, new_price):
        self.price = new_price 

product = Product("Laptop", 3500)
product.currency = "EURO"
Product.currency = "EUR"
product2 = Product("Monitor", 1200)
print(product.get_total_price(3)+product2.get_total_price(3))    

product.set_price(3200);
print(product.get_total_price(3))
print(product.currency)
print(product2.currency)

class DigitalProduct(Product):
    def __init__(self, name, price, file_size):
        super().__init__(name, price)
        self.file_size = file_size
    def get_total_price(self, quantity):
        total = super().get_total_price(quantity)
        return total * 0.9 if quantity > 1 else total
        
ebook = DigitalProduct("Python Book", 50, 15)
print(ebook.name) 
print(ebook.file_size)
print(ebook.get_total_price(3)) 
print(type(ebook))   
print(type(product))
print(isinstance(product, DigitalProduct))
print(isinstance(ebook, Product))