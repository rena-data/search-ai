## 개요
<!-- 무엇을 왜 바꿨는지 1~3줄. 관련 티켓: DOXA-x -->

## 변경 사항
-

## 체크리스트
- [ ] 타입 힌트 적용
- [ ] Pydantic 경계 계약(요청/응답)
- [ ] 로깅 · 예외 처리
- [ ] pytest 통과 (`pytest`)
- [ ] 문서/README 갱신
- [ ] Conventional Commit 형식 (`feat|fix|docs|chore|test|refactor(scope): ...`)

## 테스트 방법
```bash
pytest
uvicorn doxa.main:app --reload  # /health 확인
```

## 스크린샷 / 로그
<!-- 필요 시 -->
