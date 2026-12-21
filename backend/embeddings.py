"""中文向量索引。重建只依赖现存段落，绝不重新登记摘要。"""
import argparse
import json
import math
import os
from dataclasses import dataclass

import httpx

from .database import connection, initialize
from .knowledge import digest


class EmbeddingUnavailable(Exception):
    pass


@dataclass(frozen=True)
class Encoder:
    url: str
    model: str
    revision: str
    dim: int

    @classmethod
    def configured(cls):
        url = os.getenv("EMBEDDING_BASE_URL", "").strip()
        if not url:
            return None
        try:
            dim = int(os.getenv("EMBEDDING_DIM", "512"))
            if not 1 <= dim <= 16000:
                raise ValueError
        except ValueError as exc:
            raise EmbeddingUnavailable("嵌入维度配置错误") from exc
        return cls(url.rstrip("/"), os.getenv("EMBEDDING_MODEL", "BAAI/bge-small-zh-v1.5"),
                   os.getenv("EMBEDDING_REVISION", "1"), dim)

    @property
    def key(self):
        return self.model, self.revision, self.dim

    def encode(self, texts):
        key = os.getenv("EMBEDDING_API_KEY")
        headers = {"Authorization": "Bearer " + key} if key else {}
        try:
            response = httpx.post(self.url + "/embeddings", headers=headers,
                                  json={"model": self.model, "input": texts}, timeout=15)
            response.raise_for_status()
            items = sorted(response.json()["data"], key=lambda item: item["index"])
            if [x["index"] for x in items] != list(range(len(texts))):
                raise ValueError
            result = []
            for item in items:
                vector = [float(x) for x in item["embedding"]]
                if (len(vector) != self.dim or not any(vector)
                        or not all(math.isfinite(x) and abs(x) < 1e30 for x in vector)):
                    raise ValueError
                result.append(json.dumps(vector))
            return result
        except (httpx.HTTPError, httpx.InvalidURL, KeyError, TypeError, ValueError, OverflowError) as exc:
            raise EmbeddingUnavailable("嵌入服务不可用或返回维度错误") from exc


def chunks(row):
    """异常 JSON 不能让其他可用版本无法检索。"""
    try:
        parts = json.loads(row["chunks"])
    except (ValueError, TypeError):
        return []
    if not isinstance(parts, list) or not all(isinstance(s, str) and s.strip() for s in parts):
        return []
    return parts


def sync_vectors(db, rows, encoder, force=False):
    """每个文档版本、编码器和段号独立更新，可在事务回滚后重试。"""
    written = 0
    for row in rows:
        key = encoder.key + (row["id"], row["v"])
        existing = db.execute("""SELECT chunk, content_hash FROM chunk_vectors
            WHERE (model,revision,dim,doc_id,v)=(%s,%s,%s,%s,%s)""", key).fetchall()
        known = {item["chunk"]: item["content_hash"] for item in existing}
        parts = chunks(row)
        pending = []
        for number, text in enumerate(parts, 1):
            fingerprint = digest(text.encode())
            if force or known.get(number) != fingerprint:
                pending.append((number, fingerprint, text))
        for start in range(0, len(pending), 32):
            batch = pending[start:start+32]
            vectors = encoder.encode([text for _, _, text in batch])
            with db.cursor() as cur:
                cur.executemany("""INSERT INTO chunk_vectors
                    (model,revision,dim,doc_id,v,chunk,content_hash,embedding)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s::public.vector)
                    ON CONFLICT (model,revision,dim,doc_id,v,chunk) DO UPDATE
                    SET content_hash=excluded.content_hash, embedding=excluded.embedding""",
                    [key + (n, h, vec) for (n, h, _), vec in zip(batch, vectors, strict=True)])
            written += len(batch)
    return written


def semantic_scores(db, rows, question, encoder):
    """库和版本范围由调用方先限定。小型题库使用 pgvector 精确余弦搜索。"""
    if not rows or encoder is None:
        return {}
    sync_vectors(db, rows, encoder)
    if encoder.model == "BAAI/bge-small-zh-v1.5":
        question = "为这个句子生成表示以用于检索相关文章：" + question
    query, = encoder.encode([question])
    hits = db.execute("""SELECT doc_id,v,chunk,
        1-(embedding OPERATOR(public.<=>) %s::public.vector) AS score
        FROM chunk_vectors JOIN unnest(%s::text[],%s::int[]) AS scope(doc_id,v) USING(doc_id,v)
        WHERE (model,revision,dim)=(%s,%s,%s)""",
        (query, [r["id"] for r in rows], [r["v"] for r in rows], *encoder.key))
    return {(r["doc_id"], r["v"], r["chunk"]): r["score"] for r in hits}


def main():
    parser = argparse.ArgumentParser(description="按已有分块增量构建向量")
    parser.add_argument("--kb-id")
    parser.add_argument("--force", action="store_true", help="重新编码选定范围内的全部版本")
    args = parser.parse_args()
    encoder = Encoder.configured()
    if not encoder:
        parser.error("请配置 EMBEDDING_BASE_URL")
    initialize()
    from .ledger import commitment
    with connection() as db:
        rows = db.execute("""SELECT d.*,r.file_hash,r.merkle,r.meta_hash FROM docs d
            JOIN documents m USING(id) JOIN registry r USING(id,v)
            WHERE m.kb_id=coalesce(%s,m.kb_id) ORDER BY d.seq""", (args.kb_id,)).fetchall()
        for row in rows:
            if not chunks(row) or commitment(row) != (row["file_hash"], row["merkle"], row["meta_hash"]):
                raise ValueError(f"摘要不匹配，拒绝重建 {row['id']} V{row['v']}")
        count = sync_vectors(db, rows, encoder, args.force)
    print(json.dumps(dict(model=encoder.model, revision=encoder.revision, dim=encoder.dim,
                          versions=len(rows), written=count)))


if __name__ == "__main__":
    main()
