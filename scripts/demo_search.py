"""실검색 데모 — 색인 후 BM25 vs 하이브리드 비교.

실행:  docker compose up -d elasticsearch  후  python -m scripts.demo_search

시나리오: 문서엔 '매출/실적/영업이익'이라 적혀있고, 검색어는 '회사가 돈을 얼마나 벌었나'.
→ 단어가 안 겹쳐서 BM25는 못 찾고, 의미로 찾는 하이브리드가 찾아내는 걸 보여준다.
"""

from doxa.embedding import get_embedder
from doxa.models.chunk import build_chunks
from doxa.search import (
    create_index,
    delete_index,
    get_client,
    index_chunks,
    search_bm25,
    search_hybrid,
)

DOCS = [
    "2024년 4분기 매출이 전년 대비 15% 증가했다.",
    "신제품 출시로 실적이 크게 개선되었다.",
    "영업이익률이 두 자릿수로 회복되었다.",
    "다음 주 정기 회의는 본사 3층 대회의실에서 열린다.",
    "직원 복지 제도로 사내 카페 무료 이용권을 제공한다.",
]
INDEX = "doxa-demo"
QUERY = "회사가 돈을 얼마나 벌었나"


def show(title: str, results: list[dict]) -> None:
    print(f"\n[{title}]")
    if not results:
        print("  (결과 없음)")
    for i, r in enumerate(results, 1):
        score = f"{r['score']:.3f}" if r["score"] is not None else "  -  "
        print(f"  {i}. ({score}) {r['text']}")


def main() -> None:
    client = get_client()
    emb = get_embedder()

    delete_index(client, INDEX)
    create_index(client, INDEX, dim=emb.dimension)

    chunks = build_chunks("실적보고서.pdf", DOCS)
    vectors = emb.embed([c.text for c in chunks])
    n = index_chunks(client, INDEX, chunks, vectors)
    print(f"색인 완료: {n}개 청크 (임베딩 {emb.dimension}차원)")
    print(f"검색어: '{QUERY}'  ← 문서엔 없는 표현(매출/실적/영업이익으로 적힘)")

    show("BM25 (키워드)", search_bm25(client, INDEX, QUERY, size=3))
    show("하이브리드 (키워드+의미)", search_hybrid(client, INDEX, QUERY, emb.embed_query(QUERY), size=3))

    delete_index(client, INDEX)


if __name__ == "__main__":
    main()
