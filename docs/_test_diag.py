import json, os, uuid, urllib.request
API="http://127.0.0.1:5000"
def post(p, fields, fp):
    b=uuid.uuid4().hex; body=b""
    for k,v in fields.items():
        body+=(f"--{b}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n").encode()
    body+=(f"--{b}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{os.path.basename(fp)}\"\r\nContent-Type: image/jpeg\r\n\r\n").encode()
    body+=open(fp,"rb").read()+b"\r\n"+f"--{b}--\r\n".encode()
    r=urllib.request.Request(API+p, data=body, headers={"Content-Type":f"multipart/form-data; boundary={b}"})
    return json.loads(urllib.request.build_opener(urllib.request.ProxyHandler({})).open(r, timeout=120).read())
for tag,fp,extra in [
  ("番茄早疫病+高温高湿", "data/test_samples/tomato_early_blight_1.jpg", {"crop_type":"tomato","conf":"0.35","temp":"26","humidity":"92"}),
  ("草莓健康叶", "data/test_samples/strawberry_leaf_1.jpg", {"crop_type":"strawberry","conf":"0.35"}),
  ("玉米锈病+干热", "data/test_samples/corn_rust_2.jpg", {"crop_type":"corn","conf":"0.35","temp":"31","humidity":"45"}),
]:
    d=post("/api/diagnose", extra, fp)["data"]; dg=d["diagnosis"]
    print("="*72); print(tag)
    print(" 结论:", dg["health_conclusion"], "| 主诊:", (dg["primary"] or {}).get("name_cn","无"), "| 严重度:", dg["severity"]["level_cn"])
    print(" 生长:", "绿%.2f 黄%.2f 褐%.2f 健康分%s"%(d["growth"]["green_ratio"],d["growth"]["yellow_ratio"],d["growth"]["brown_ratio"],d["growth"]["health_score"]))
    dfc=dg["deficiency"]; print(" 缺素:", (dfc["name_cn"],dfc["confidence"],"受病害干扰" if dfc.get("disturbed_by_disease") else "独立") if dfc else None)
    print(" 环境:", [h["id"] for h in (dg["environment"] or {}).get("matched",[])])
    print(" 首要措施:", dg["plan"]["immediate"][0][:90] if dg["plan"]["immediate"] else "-")
