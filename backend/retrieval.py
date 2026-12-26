"""v1 混合检索与资格核验。调用方传入已授权的库列表。"""
import os
import re
import unicodedata
from time import perf_counter

import httpx

from . import bm25
from .embeddings import Encoder, chunks, semantic_scores
from .knowledge import similarity
from .checks import ISSUER_JOIN
from .ledger import commitment, LocalLedger


class VerificationUnavailable(Exception):
    pass


SOURCE_QUERY = """SELECT d.*, m.kb_id, pub.account AS issuer_account,
        k.enabled AS kb_enabled, o.enabled AS org_enabled FROM docs d
        JOIN documents m ON (d.id,d.org_id)=(m.id,m.org_id)
        JOIN knowledge_bases k ON (k.id,k.org_id)=(m.kb_id,m.org_id)
        JOIN orgs o ON o.id=m.org_id
        """ + ISSUER_JOIN


def versions(db, kb_ids):
    # A 组也使用同一个候选池。这里不读登记表，不对历史版本预先判分。
    return db.execute(SOURCE_QUERY + """
        WHERE k.enabled AND o.enabled AND m.kb_id=ANY(%s) ORDER BY d.seq DESC""",
        (kb_ids,)).fetchall()


def local_check(db, row):
    """local 下的 V01 适配。旧版无账号关联时仅能核对登记署名和审核记录。"""
    reg = db.execute("""SELECT r.*, u.username AS publisher,u.org_id AS publisher_org,
        a.action,a.reviewer_id,reviewer.username AS approved_by,reviewer.org_id AS reviewer_org
        FROM registry r LEFT JOIN users u ON u.id=%s
        LEFT JOIN LATERAL (SELECT action,reviewer_id FROM reviews
            WHERE (doc_id,v)=(r.id,r.v) ORDER BY seq DESC LIMIT 1) a ON true
        LEFT JOIN users reviewer ON reviewer.id=a.reviewer_id
        WHERE (r.id,r.v)=(%s,%s)""", (row["author_id"], row["id"], row["v"])).fetchone()
    if not reg:
        return dict(eligible=False, ledger="local", reasons=["missing"])
    try:
        actual = commitment(row)
    except (ValueError, TypeError, IndexError, AttributeError):
        actual = (None, None, None)
    file_ok, root_ok, metadata_ok = (x == reg[k] for x, k in
                                    zip(actual, ("file_hash", "merkle", "meta_hash")))
    issuer = bool(row["author"]) and (not row["author_id"] or
        (reg["publisher"] == row["author"] and reg["publisher_org"] == row["org_id"]))
    approved = bool(reg["reviewer"]) and reg["reviewer"] != row["author"]
    if row["author_id"]:
        valid_publisher, valid_reviewer = LocalLedger(db).identities(row, reg)
        issuer = issuer and valid_publisher
        approved = approved and valid_reviewer
    if row["filename"] is not None:  # D02/D03 具备独立的结构化审核日志
        issuer = issuer and bool(row["author_id"])
        approved = (approved and reg["action"] == "approve" and
                    reg["reviewer_id"] != row["author_id"] and
                    reg["approved_by"] == reg["reviewer"] and reg["reviewer_org"] == row["org_id"])
    reasons = [reason for ok, reason in (
        (file_ok, "file_mismatch"), (root_ok, "chunk_mismatch"),
        (metadata_ok, "metadata_mismatch"), (issuer, "issuer_mismatch"),
        (approved, "unapproved"), (reg["status"] == "active" and row["sync"] == "confirmed", "inactive")
    ) if not ok]
    return dict(eligible=not reasons, ledger="local", reasons=reasons, status=reg["status"],
                file_ok=file_ok, root_ok=root_ok, metadata_ok=metadata_ok,
                issuer_ok=issuer, approved=approved)


def verify(db, row, ledger, verifier=None):
    if ledger == "local":
        return local_check(db, row)
    # 3 号的适配器负责实时回读。断链、回执未确认或版本错位均不能变成本地成功。
    if ledger != "fisco" or verifier is None:
        raise VerificationUnavailable
    try:
        check = verifier(db, row)
        if (check["ledger"] != "fisco" or type(check["eligible"]) is not bool
                or (check["doc_id"], check["v"]) != (row["id"], row["v"])
                or "chain_unavailable" in check["reasons"]):
            raise VerificationUnavailable
        if check["eligible"] and (check["status"] != "active" or check["reasons"] or
                not all(check[k] is True for k in ("issuer_ok","approved","file_ok","root_ok","metadata_ok"))):
            raise VerificationUnavailable
        return check
    except (httpx.HTTPError, OSError, KeyError, TypeError, ValueError) as exc:
        raise VerificationUnavailable from exc


# 仅用于检索，绝不改变登记原文。保留对象与问题属性，避免共用“开放时间”等导致误引。
ALIASES = {
    "奖助金": "奖学金", "实验场所": "实验室", "图书借阅": "借阅", "关门": "闭馆",
    "几点开门": "开放时间", "开放时段": "开放时间",
    "名次": "排名", "百分之几": "排名", "排行": "排名", "门槛": "条件",
    "资料": "材料", "递交": "交", "提交": "交", "交到": "交至", "交给": "交至",
    "关灯": "熄灯", "寝室": "宿舍", "最多": "上限",
    "批假": "审批", "批准": "审批", "报名": "申请", "截止时间": "截止",
}
SUBJECTS = ("自习室", "实验室", "奖学金", "请假", "图书馆", "借阅", "选课", "宿舍")
FACETS = (
    ("截止", "截至", "最后期限"), ("下载",), ("携带", "带入"), ("饮料", "饮品"),
    ("周末", "双休日"), ("跨专业",), ("换房", "调宿"), ("费用", "收费", "多少钱"),
    ("排名", "专业前", "前几", "前多少"), ("交至", "交往", "交哪里"), ("材料", "申请表"),
    ("开放", "开门", "开馆"), ("闭馆", "关闭"), ("熄灯",), ("审批", "审核"),
    ("条件", "资格", "要求", "排名"), ("上限", "限额", "排名", "专业前"),
)


def normalize(text):
    text = re.sub(r"\s+", "", unicodedata.normalize("NFKC", text).lower())
    for phrase, term in ALIASES.items():
        text = text.replace(phrase, term)
    return text


def contextualize(question, history):
    query = normalize(question)
    if any(term in query for term in SUBJECTS) or not history:
        return query
    # 只从近期问题补回主题。指代型追问沿用最近一次明确的问题，不使用旧回答。
    if re.fullmatch(r"(那|那么)?(现在|新版|新规|目前|最新|换版后|批准后|审核后)(的规定|是怎样|是多少|怎么样|如何|呢|呢现在)?[?。]?", query):
        return normalize(history[0])
    if len(query) <= 24 and (re.search(r"^(那|它|该|还要|还需|这个|这项)", query)
                             or any(t in query for group in FACETS for t in group)):
        for previous in history:
            for term in SUBJECTS:
                if term in normalize(previous):
                    return term + query
    return query


WHEN = re.compile(r"什么时候|啥时候|何时|时间|几点|几月|几号|哪天|哪一天|多久|几天|日期")
TIME_VALUE = re.compile(
    r"\d[:时点]|[一二三四五六七八九十]点|[\d一二三四五六七八九十两]+(?:个工作日|工作日|天|周|日|号|月|小时)"
    r"|(?:周|星期)[一二三四五六日天]|(?:学期|月|年)(?:初|中旬|底|末)|每(?:年|月|周|学期)|(?:审核|审批|公示|开学|放假|评审)(?:结束|通过)?[前后]")


def support(query, title, text, lexical, semantic):
    body = normalize(text)
    full = normalize(title) + body
    if any(term in query and term not in full for term in SUBJECTS):
        return "subject"
    if any(term in query and term not in body for term in ("天气", "时长", "地址", "电话", "邮箱", "地点", "网址")):
        return "attribute"
    # “申请条件”与“申请材料”需要落在相应段落，标题相同不能代替证据。
    for terms in FACETS:
        if any(t in query for t in terms) and not any(t in body for t in terms):
            return "attribute"
    if WHEN.search(query) and not TIME_VALUE.search(body):
        return "time"
    if not re.search(r"\w", query):
        return "weak"
    overlap = similarity(query, body)
    if (lexical >= 0.13 and overlap >= 0.09) or semantic >= 0.72:
        return ""
    return "weak"


def ranked(rows, query, dense):
    """两路完整排序，用加权倒数排名融合。延后截取 top_k，避免旧版挤占名额。"""
    candidates = {}
    for row in rows:
        for n, text in enumerate(chunks(row), 1):
            key = row["id"], row["v"], n
            lexical = max(similarity(query, normalize(text)),
                          similarity(query, normalize(row["title"] + text)))
            candidates[key] = dict(doc_id=key[0], v=key[1], chunk=n, text=text,
                                   keyword=round(lexical, 6), semantic=round(dense.get(key, 0), 6),
                                   score=0.0)
    for channel in ("keyword", "semantic"):
        keys = [k for k in candidates if candidates[k][channel] > 0]
        keys.sort(key=lambda k: -candidates[k][channel])
        for rank, key in enumerate(keys, 1):
            hit = candidates[key]
            hit[channel + "_rank"] = rank
            hit["score"] += (0.5 if dense else 1) * 61 / (60 + rank)
    return sorted(candidates.values(), key=lambda x: -x["score"])


def model_enabled():
    return bool(os.getenv("LLM_API_KEY")) or os.getenv("QA_ADAPTIVE") == "1"


def select(db, rows, question, *, history=(), top_k=3, group="central", verifier=None,
           experiment=False, personal_model=False):
    generative = (personal_model or model_enabled()) and not experiment
    if generative:
        query = question
    else:
        query = contextualize(question, history) if history else normalize(question)
    encoder = None if generative else Encoder.configured()
    ledger = "fisco" if group == "chain" else "local"
    checks, sources = {}, []
    verify_seconds = 0.0
    blocked = 0
    if group == "plain" and not experiment:
        raise ValueError("普通 RAG 只允许在隔离实验入口运行")
    if not experiment:
        # 尚未登记的换版可能查不到链记录，不能阻塞旧版或送往嵌入服务。
        rows = [row for row in rows if row["sync"] == "confirmed"]
    # 业务流中，未通过校验的段落也不能外发给嵌入服务。隔离实验要保留异常候选。
    if (generative or encoder) and not experiment:
        before = perf_counter()
        eligible = []
        for row in rows:
            check = verify(db, row, ledger, verifier)
            checks[row["id"], row["v"]] = check
            if check["eligible"] and row["sync"] == "confirmed":
                eligible.append(row)
            else:
                blocked += len(chunks(row))
        verify_seconds = perf_counter() - before
        rows = eligible
    if generative:
        candidates = bm25.search(rows, question, history)
    else:
        candidates = ranked(rows, query, semantic_scores(db, rows, query, encoder))
    by_version = {(row["id"], row["v"]): row for row in rows}
    for hit in candidates:
        key = hit["doc_id"], hit["v"]
        row = by_version[key]
        miss = None if generative else support(query, row["title"], hit["text"], hit["keyword"], hit["semantic"])
        if miss:
            hit["excluded"] = [miss]
            continue
        if group != "plain" and key not in checks:
            before = perf_counter()
            checks[key] = verify(db, row, ledger, verifier)
            verify_seconds += perf_counter() - before
        check = checks.get(key)
        hit["checked"] = check is not None
        if check is not None and (not check["eligible"] or row["sync"] != "confirmed"):
            hit["excluded"] = check["reasons"] or ["inactive"]
            blocked += 1
            continue
        if len(sources) >= top_k:
            hit["excluded"] = ["top_k"]
            continue
        source = {k: hit[k] for k in ("doc_id", "v", "chunk", "text")}
        source.update(title=row["title"], org_name=row["org"], score=round(hit["score"], 6),
                      verified=check is not None, ledger=ledger)
        if check and ledger == "fisco" and check.get("tx_hash"):
            source["tx_hash"] = check["tx_hash"]
        sources.append(source)
    metrics = dict(checks=len(checks), blocked=blocked,
                   verified=sum(all(c.get(k) for k in ("file_ok","root_ok","metadata_ok"))
                                for c in checks.values()))
    trace = dict(retrieved=candidates, context=sources, checks=[
        dict(doc_id=key[0], v=key[1], reasons=value["reasons"], eligible=value["eligible"])
        for key, value in checks.items()], verify_ms=round(verify_seconds * 1000, 3),
        ledger=ledger, top_k=top_k, encoder=encoder.key if encoder else None)
    if generative:
        return question, sources, metrics, trace
    prompt = question if query == normalize(question) else query
    return prompt, sources, metrics, trace
