from .validation import validate_number

def add(a, b):
    validate_number(a)
    validate_number(b)    
    return a + b


def subtract(a, b):
    validate_number(a)
    validate_number(b)    
    return a - b


def multiply(a, b):
    validate_number(a)
    validate_number(b)    
    return a * b