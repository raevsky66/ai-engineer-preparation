def validate_number(value):
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        raise TypeError("Ожидается число")