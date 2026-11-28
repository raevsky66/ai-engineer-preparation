# Работа с файлами

# with open("data.txt", "r", encoding="utf-8") as file:
#     content = file.read()
#     print(content)
def read_file(filename):
    with open(filename, "r", encoding="utf-8") as file:
        # lines = file.readlines()
        # for line in lines:
        #     print(line.strip())
        for line in file:
            print(line.strip())

def save_names(names, filename):
   with open(filename, "a", encoding="utf-8") as file:
       file.write("\n".join(names) + "\n")

names = ["Иван", "Анна", "Петр"]
save_names(names, "data1.txt")
#read_file("data1.txt")

def read_file_safe(filename):
    try:
        with open(filename, "r", encoding="utf-8") as file:
           for line in file:
               print(line.strip()) 
    except FileNotFoundError:      
       print(f"Файл не найден: {filename}")
   
 
 
read_file_safe("data1.txt")
read_file_safe("missing.txt")