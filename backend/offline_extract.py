"""仅供未配置语言模型的轻量开发模式与离线对照实验使用。"""
import re

from .retrieval import SUBJECTS, TIME_VALUE, WHEN, normalize


# 排名分数只用于召回。摘录或生成前，要求同一句包含所问的对象、限定词和明确的值。
UNKNOWN = re.compile(r"未明确|未说明|未规定|暂无|待定|另行|另见|尚未|待通知|以.{0,12}为准|详见|未公布|未确定|不详")
NUMBER_WORD = r"(?:\d+(?:\.\d+)?|[零一二三四五六七八九十百千万两]+)"
VALUE_RULES = (
    (r"多少钱|费用|金额|收费|价格|学费", NUMBER_WORD + r"(?:万)?元|免费|免收|不收费"),
    (r"电话|热线", r"\d[\d-]{4,}"),
    (r"邮箱", r"[\w.+-]+@[\w.-]+\.\w+"),
    (r"网址|链接", r"https?://|www\."),
    (r"几天|多少天|多久|多长时间|时长", NUMBER_WORD + r"个?(?:工作日|天|小时|分钟|周|月|年)"),
    (r"几点", r"\d:\d\d|" + NUMBER_WORD + r"[时点]"),
    (r"哪里|哪儿|何处|地点|地址|在哪", r"(?:交至|位于|设在|地点为|地址为|地址:|地点:|前往|在).+"),
    (r"为什么|为何|原因", r"因为|由于|原因是|为了|因.+故"),
    (r"如何|怎么|方式|流程", r"通过|登录|前往|步骤|流程为|方式为|先.+再|交至"),
    (r"是否|能否|可以|能不能|可不可以|吗$", r"允许|禁止|可以|可申请|不得|不予|不能|必须|须|无需|不需要|应当"),
)
# 只去除问句结构，保留任意领域的实词，避免只凭一个已有关键词作答。
QUESTION_WORDS = re.compile(
    r"请问|请告诉我|我想知道|什么时间|什么时候|啥时候|何时|哪一天|哪天|几月|几号|几点|多久|"
    r"多长时间|多少钱|多少|几(?=[天册次人个本份])|哪些|哪儿|哪里|何处|谁|时间|日期|什么|为什么|为何|"
    r"怎么|如何|是否|能否|能不能|可不可以|可以|需要|包括|包含|有哪些|以及|并且|和|与|"
    r"的|是|要|有|为|[、,?。!]|[呢吗啊呀]$")
DECLARATION = re.compile(r"^(?:包括|包含|如下|分别为|需提供|需提交|需|须|(?:调整|变更|修改)?为|是|有|:)[^。]+")


def explicit_answer(query, sentence, title):
    body = normalize(sentence)
    if not body or UNKNOWN.search(body) or "?" in body:
        return False
    q = query.strip("?。!").removeprefix("那")
    # 标题可以补足主题，但不能补足问题所问的属性。
    for subject in SUBJECTS:
        if subject in q:
            if subject not in body and subject not in title:
                return False
            if subject not in body or q.startswith(subject):
                q = q.replace(subject, "", 1)
    q = q.removeprefix("那")
    # 申请等动作与具体指标之间允许有修饰语；上限需要原文明确的边界。
    fields = re.sub(r"(申请|办理|提交)(?=.{2,})", r"\1、", q)
    if "上限" in fields:
        if not re.search(r"上限|不超过|至多|前\d", body):
            return False
        fields = fields.replace("上限", "、")
    terms = [term for term in QUESTION_WORDS.split(fields) if term]
    if not terms and re.search("多少钱|几册|几人|几份|上限", q):
        terms = [subject for subject in SUBJECTS if subject in query and subject in body]
    if not terms or any(term not in body for term in terms):
        return False
    # 逗号连接的独立事项不能互借数值。保留“超过三天，须经审批”这类条件句。
    clauses = re.split(r"[,，]", body)
    if len(clauses) > 1 and not re.search(r"[,，](?:且|须|需|应|则|方可|必须)", body):
        return any(explicit_answer(query, clause, title) for clause in clauses)
    unit = re.search(r"(?:多少|几)(册|次|人|个|本|份|学分|天|元|小时|分钟)", q)
    if unit and not re.search(NUMBER_WORD + unit[1], body):
        return False
    typed = False
    for intent, value in VALUE_RULES:
        if re.search(intent, q):
            if not re.search(value, body):
                return False
            typed = True
    if WHEN.search(q):
        if not TIME_VALUE.search(body):
            return False
        typed = True
    if ("多少" in q and "多少钱" not in q) or re.search("几[册次人个本份]", q):
        if not re.search(NUMBER_WORD, body):
            return False
        typed = True
    if typed:
        return True
    if re.search("哪些|有什么|什么材料", q):
        return bool(re.match(r"(?:包括|包含|如下|分别为|需提供|需交|为|有|:).+", body.split(terms[-1], 1)[1]))
    # 开放式问题必须有明示的定义、列举或数值，不能把标题或重复提问当成答案。
    targets = terms if re.search("以及|并且|和|与|、", q) else [terms[-1]]
    return all(DECLARATION.match(body.split(term, 1)[1]) or
               re.match(r"(?:前|为前)?\d", body.split(term, 1)[1]) for term in targets)


def evidence_for(question, sources):
    query = normalize(question)
    evidence = []
    for source in sources:
        title = normalize(source.get("title", ""))
        for sentence in re.split(r"(?<=[。！？；;\n])", source["text"]):
            sentence = sentence.strip()
            if sentence and explicit_answer(query, sentence, title):
                evidence.append((source, sentence))
    return evidence
