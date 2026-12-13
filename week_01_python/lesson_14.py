import numpy


def loss(w):
    return (w-3)**2

def gradient(w):
    return 2*(w-3)

w = 0.
lr = 1.1

for i in range(20):
    w = w - lr*gradient(w)
    print(f"{i+1}: w = {w} loss: {loss(w)}")