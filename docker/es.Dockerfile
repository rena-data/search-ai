# Elasticsearch + 한글 형태소 분석기(nori) 플러그인.
# 기본 분석기는 "매출은"을 통째로 한 토큰으로 봐서 "매출" 검색에 안 걸린다.
# nori는 "매출은" → [매출, 은]으로 분해해 한글 검색이 제대로 된다.
FROM docker.elastic.co/elasticsearch/elasticsearch:8.15.3
RUN bin/elasticsearch-plugin install --batch analysis-nori
