src = open("pkvlink.py").read().split("\n")
for i in range(382, min(len(src), 425)):
    print("%d: %s" % (i + 1, src[i][:150]))
