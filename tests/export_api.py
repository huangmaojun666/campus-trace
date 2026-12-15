"""在项目根目录运行 python -m tests.export_api，使用临时数据库、禁用外部模型。"""
import base64
import json
from tests.isolation import isolated, sign_in
from unittest.mock import patch
from fastapi.testclient import TestClient
from backend import main

def export():
    docs = main.BASE / "docs"
    cases = []
    with isolated(), \
            patch.dict(main.os.environ, LLM_API_KEY=""), TestClient(main.app) as client:
        headers = {role: sign_in(client, role) for role in ("student","publisher","reviewer")}
        def call(name, path, body=None, expected=200):
            method = "GET" if body is None else "POST"
            role = "student" if path == "/api/ask" else "reviewer" if path.endswith("/review") else "publisher"
            response = client.request(method, path, json=body, headers=headers[role])
            assert response.status_code == expected, (name, response.text)
            data = response.json()
            cases.append(dict(name=name,method=method,path=path,body=body,status=expected,response=data))
            return data

        spec = client.get("/openapi.json").json()
        path = "/api/documents"
        body = dict(title="自习室管理办法",org="学生处",
                    content=base64.b64encode("自习室开放至晚上九点。".encode()).decode(),pdf=False)
        first = call("新建",path,body)
        review = f"{path}/{first['id']}/1/review"
        call("列表含待审正文",path)
        call("通过",review,{"action":"active"})
        call("重复通过",review,{"action":"active"},409)
        q = {"question":"自习室开放至几点？"}
        assert call("命中","/api/ask",q)["sources"][0]["id"] == first["id"]
        body2 = dict(body,id=first["id"],content=base64.b64encode("自习室开放至晚上十点。".encode()).decode())
        call("换版",path,body2)
        call("重复提交",path,body2,400)
        call("驳回",review.replace("/1/","/2/"),{"action":"rejected"})
        call("废止",review,{"action":"revoked"})
        assert all(s["id"] != first["id"] for s in call("废止后排除原版本","/api/ask",q)["sources"])
        assert call("无匹配","/api/ask",{"question":"火星移民费用"})["mode"] == "拒答"
        call("版本不存在",review.replace("/1/","/3/"),{"action":"active"},404)
        call("文档不存在",path,dict(body,id="missing"),404)
        call("问题过短","/api/ask",{"question":"a"},422)
        with patch.dict(main.os.environ, LLM_API_KEY="test"), \
                patch("backend.rag.httpx.post",side_effect=main.httpx.ConnectError("offline")):
            call("模拟模型配置或调用失败","/api/ask",{"question":"奖学金申请条件是什么？"},502)
        for name, data in [("openapi",spec),("examples",cases)]:
            (docs/(name+".json")).write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
        print(sum(len(item) for item in spec["paths"].values()), "operations,",len(cases),"examples")
        print(body["content"])

if __name__ == "__main__":
    export()
