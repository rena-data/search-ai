# API Rate Limiting 및 에러 코드 표준

## Rate Limiting 정책
- 외부 연동 API는 Redis 기반 **토큰 버킷(Token Bucket)** 알고리즘으로 요청량을 제어한다.
- 기본 할당량은 API 키당 **분당 120회(Burst 30회)**이며, 엔터프라이즈 플랜 고객은 분당 1,200회까지 상향할 수 있다.
- 한도 초과 시 HTTP **429 Too Many Requests**와 함께 `Retry-After` 헤더(초 단위 대기 시간)를 반환한다.

## 표준 에러 응답 및 멱등성
- 모든 에러 응답은 `{"code": "...", "message": "...", "request_id": "..."}` JSON 포맷으로 통일한다.
- 결제·주문 등 상태 변경 POST 요청에는 `Idempotency-Key` 헤더를 필수로 요구하며, 동일 키 재전송 시 24시간 동안 최초 처리 결과를 재반환한다.
