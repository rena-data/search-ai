# CI/CD 배포 및 롤백 가이드

## 배포 파이프라인
- `main` 브랜치에 PR이 병합되면 GitHub Actions가 자동으로 Lint(ruff), 단위 테스트(pytest), Docker 이미지 빌드를 수행한다.
- 프로덕션 배포는 **Canary 10% 트래픽 전환**으로 시작해 15분간 에러율과 P95 지연시간을 관찰한 뒤 100%로 점진 확대한다.
- 데이터베이스 스키마 변경은 무중단 배포를 위해 **Expand-Contract 패턴**을 준수한다.

## 자동 롤백 조건 및 수동 복구
- 5xx 에러율이 **1%를 초과**하거나 P95 응답 시간이 **1,500ms 이상** 3분 연속 지속되면 Argo Rollouts가 이전 안정 버전으로 자동 롤백한다.
- 수동 롤백이 필요한 경우 `kubectl argo rollouts undo doxa-api -n prod` 명령을 실행하고 `#deploy-alerts` 채널에 사유를 공유한다.
