import io,os
a=io.open("说明.md",encoding="utf-8").read()
b=io.open("_append_round40.md",encoding="utf-8").read()
io.open("说明.md","w",encoding="utf-8").write(a.rstrip()+"\n"+b)
print("说明.md 现在", os.path.getsize("说明.md"), "字节")
