"""전략 업그레이드 통합 단위 테스트.

커버리지:
1. 엔터프라이즈 커넥터 프레임워크(Notion/Slack/로컬) 증분 동기화(add/skip/update) + ACL 매핑 + API
2. 표 보존 청킹(Table-Aware Chunking) — 소형 표 원자 보존 & 대형 표 행 경계 분할
3. 멀티턴 질의 재작성(rewrite_query_with_history) & 저신뢰도 재검색(retrieve_with_retry)
4. 인라인 인용 하이라이트 검증 패널(render_citation_verification_panel_html)
"""

from __future__ import annotations

import json

from fastapi.testclient import TestClient

from doxa.api.app import create_app
from doxa.api.routes import connectors as connectors_route
from doxa.chunking import chunk_by_window
from doxa.connectors import (
    LocalFolderConnector,
    NotionExportConnector,
    SlackExportConnector,
    SyncState,
    map_source_acl,
)
from doxa.core.config import get_settings
from doxa.services import rag
from ui.helpers import (
    find_matched_terms,
    infer_connector_source,
    linkify_citations_html,
    render_citation_inspector_html,
    render_citation_verification_panel_html,
)

# ─────────────────────────── 1. 커넥터 & 증분 동기화 ───────────────────────────


def test_map_source_acl_builtin_restricted_and_custom():
    dept, roles = map_source_acl("finance/2025_q3.md")
    assert dept == "finance"
    assert roles == ["finance", "admin"]

    dept_hr, roles_hr = map_source_acl("#hr-private", connector_type="slack_export")
    assert dept_hr == "hr"
    assert "hr" in roles_hr and "admin" in roles_hr and "public" not in roles_hr

    dept_priv, roles_priv = map_source_acl("confidential/secret_plan.md")
    assert dept_priv is None
    assert roles_priv == ["admin"]

    dept_pub, roles_pub = map_source_acl("general/handbook.md")
    assert dept_pub is None
    assert roles_pub == ["public"]

    dept_custom, roles_custom = map_source_acl(
        "partner-alpha/contract.md",
        acl_rules={"partner-alpha": ["bizdev", "legal", "admin"]},
    )
    assert dept_custom == "bizdev"
    assert roles_custom == ["bizdev", "legal", "admin"]


def test_local_folder_connector_incremental_add_skip_update(tmp_path):
    docs_root = tmp_path / "docs"
    fin_dir = docs_root / "finance"
    fin_dir.mkdir(parents=True)
    doc_a = fin_dir / "q3_report.md"
    doc_a.write_text("# Q3 매출 보고서\n매출은 142억 원입니다.", encoding="utf-8")
    doc_b = docs_root / "handbook.txt"
    doc_b.write_text("사내 온보딩 가이드", encoding="utf-8")

    state_file = tmp_path / "state.json"
    state = SyncState(state_file)
    connector = LocalFolderConnector(docs_root, source_name="team-drive")
    ingested: list[str] = []

    def _fake_ingest(doc):
        ingested.append(doc.filename)
        return {"filename": doc.filename, "chunk_count": 2}

    # 0) Dry-run은 상태와 색인을 변경하지 않아야 함
    dry = connector.sync_incremental(state, dry_run=True, ingest_fn=_fake_ingest)
    assert dry.dry_run is True
    assert dry.added == 2
    assert dry.skipped == 0
    assert ingested == []
    assert not state_file.exists()

    # 1) 최초 동기화: 2건 추가
    r1 = connector.sync_incremental(state, dry_run=False, ingest_fn=_fake_ingest)
    assert r1.added == 2
    assert r1.updated == 0
    assert r1.skipped == 0
    assert len(ingested) == 2
    assert state_file.is_file()

    # ACL 매핑 검증
    by_fn = {item.filename: item for item in r1.items}
    assert by_fn["local/team-drive/finance/q3_report.md"].department == "finance"
    assert by_fn["local/team-drive/finance/q3_report.md"].acl_groups == ["finance", "admin"]
    assert by_fn["local/team-drive/handbook.txt"].acl_groups == ["public"]

    # 2) 재실행(변경 없음): 2건 스킵 (영속화된 state 재로딩 포함)
    reloaded_state = SyncState(state_file)
    r2 = connector.sync_incremental(reloaded_state, dry_run=False, ingest_fn=_fake_ingest)
    assert r2.added == 0
    assert r2.updated == 0
    assert r2.skipped == 2
    assert len(ingested) == 2

    # 3) 파일 1건 내용 수정: 1건 update, 1건 skip
    doc_a.write_text("# Q3 매출 보고서 (수정)\n매출은 155억 원으로 상향.", encoding="utf-8")
    r3 = connector.sync_incremental(reloaded_state, dry_run=False, ingest_fn=_fake_ingest)
    assert r3.added == 0
    assert r3.updated == 1
    assert r3.skipped == 1
    assert len(ingested) == 3


def test_notion_and_slack_export_connectors(tmp_path):
    # Notion export (32자리 16진수 ID는 filename 고유성 보존, title은 정제된 표시 제목 + 부서 ACL 매핑)
    notion_dir = tmp_path / "notion_ws" / "HR 0123456789abcdef0123456789abcdef"
    notion_dir.mkdir(parents=True)
    (notion_dir / "연차 규정 fedcba9876543210fedcba9876543210.md").write_text(
        "# 연차 규정\n신입 사원은 15일의 연차를 받습니다.",
        encoding="utf-8",
    )
    notion = NotionExportConnector(tmp_path / "notion_ws", source_name="company-wiki")
    ndocs = notion.discover()
    assert len(ndocs) == 1
    assert ndocs[0].filename == (
        "notion/company-wiki/HR 0123456789abcdef0123456789abcdef/"
        "연차 규정 fedcba9876543210fedcba9876543210.md"
    )
    assert ndocs[0].title == "연차 규정"
    assert ndocs[0].department == "hr"
    assert "hr" in ndocs[0].acl_groups

    # Slack export (users.json 이름 해석 + 워크스페이스 네임스페이스 + 채널 ACL 매핑)
    slack_dir = tmp_path / "slack_ws"
    ch_dir = slack_dir / "finance-alerts"
    ch_dir.mkdir(parents=True)
    (slack_dir / "users.json").write_text(
        json.dumps([{"id": "U1", "profile": {"display_name": "김재무"}}]),
        encoding="utf-8",
    )
    (ch_dir / "2025-10-01.json").write_text(
        json.dumps(
            [
                {"user": "U1", "text": "3분기 마감 완료되었습니다.", "ts": "1759276800.000100"},
                {"user": "U2", "text": ""},
            ]
        ),
        encoding="utf-8",
    )
    slack = SlackExportConnector(slack_dir, source_name="corp-slack")
    sdocs = slack.discover()
    assert len(sdocs) == 1
    assert sdocs[0].filename == "slack/corp-slack/finance-alerts/2025-10-01.md"
    assert sdocs[0].department == "finance"
    assert "김재무" in sdocs[0].content
    assert "3분기 마감 완료되었습니다." in sdocs[0].content


def test_connectors_api_status_and_sync_endpoints(tmp_path, monkeypatch):
    monkeypatch.setenv("DOXA_API_AUTH_ENABLED", "false")
    get_settings.cache_clear()

    ws = tmp_path / "workspace"
    (ws / "legal").mkdir(parents=True)
    (ws / "legal" / "nda.md").write_text("비밀유지계약서 표준 조항", encoding="utf-8")
    state_path = str(tmp_path / "connector_state.json")

    monkeypatch.setattr(
        connectors_route,
        "ingest_connector_document",
        lambda doc: {"filename": doc.filename, "chunk_count": 1},
    )

    client = TestClient(create_app())

    r_status0 = client.get("/connectors/status", params={"state_path": state_path})
    assert r_status0.status_code == 200
    assert r_status0.json()["tracked_documents"] == 0
    assert "notion_export" in r_status0.json()["supported_connectors"]

    r_dry = client.post(
        "/connectors/sync",
        json={
            "connector_type": "local_folder",
            "path": str(ws),
            "dry_run": True,
            "state_path": state_path,
        },
    )
    assert r_dry.status_code == 200
    assert r_dry.json()["added"] == 1
    assert r_dry.json()["dry_run"] is True

    r_real = client.post(
        "/connectors/sync",
        json={
            "connector_type": "local_folder",
            "path": str(ws),
            "dry_run": False,
            "state_path": state_path,
        },
    )
    assert r_real.status_code == 200
    assert r_real.json()["added"] == 1
    assert r_real.json()["items"][0]["department"] == "legal"

    r_status1 = client.get("/connectors/status", params={"state_path": state_path})
    assert r_status1.status_code == 200
    assert r_status1.json()["tracked_documents"] == 1
    assert r_status1.json()["by_connector"]["local_folder"] == 1

    r_bad = client.post(
        "/connectors/sync",
        json={"connector_type": "local_folder", "path": str(tmp_path / "nope"), "dry_run": True},
    )
    assert r_bad.status_code == 400
    get_settings.cache_clear()


# ─────────────────────────── 2. 표 보존 청킹 ───────────────────────────


def test_table_aware_chunking_preserves_markdown_table_intact():
    table = (
        "| 분기 | 매출(억) | 영업이익률 |\n"
        "| --- | ---: | ---: |\n"
        "| Q1 | 110 | 15.2% |\n"
        "| Q2 | 128 | 16.8% |\n"
        "| Q3 | 142 | 18.4% |"
    )
    doc = ("앞선 본문 설명입니다. " * 15) + "\n\n" + table + "\n\n" + ("후속 요약입니다. " * 15)
    chunks = chunk_by_window(doc, size=180, overlap=30)

    # 표 전체가 단 하나의 청크 안에 온전히 보존되어야 함 (행 중간 절단 금지)
    assert any(table in c for c in chunks)
    # 표 행이 반쪽짜리로 잘린 청크가 없어야 함
    for ch in chunks:
        for line in ch.splitlines():
            if "|" in line:
                assert line.strip().startswith("|") and line.strip().endswith("|")


def test_table_aware_chunking_splits_oversized_table_on_row_boundaries():
    header = "| 항목 | 담당자 | 상태 |\n| --- | --- | --- |"
    rows = [f"| 프로젝트_{i} | 홍길동_{i} | 완료 |" for i in range(1, 10)]
    big_table = "\n".join([header, *rows])

    chunks = chunk_by_window(big_table, size=120, overlap=20)
    assert len(chunks) >= 2
    for ch in chunks:
        # 각 분할 조각이 헤더를 유지하고 모든 행이 온전해야 함
        assert "| 항목 | 담당자 | 상태 |" in ch
        for ln in ch.splitlines():
            assert ln.strip().startswith("|") and ln.strip().endswith("|")


# ─────────────────────────── 3. 멀티턴 재작성 & 저신뢰도 재검색 ───────────────────────────


def test_rewrite_query_with_history_resolves_korean_followups_offline():
    history = [
        {"role": "user", "text": "3분기 매출 보고서 요약해줘"},
        {"role": "assistant", "text": "3분기 매출은 142억 원이며 전년 대비 18% 성장했습니다."},
    ]
    rewritten_1 = rag.rewrite_query_with_history("그거 담당자는?", history)
    assert "3분기" in rewritten_1 and "매출" in rewritten_1 and "담당자는?" in rewritten_1
    assert "그거" not in rewritten_1

    rewritten_2 = rag.rewrite_query_with_history("이전 문서 기준은?", history)
    assert "3분기" in rewritten_2 and "기준은?" in rewritten_2
    assert "이전 문서" not in rewritten_2

    # 독립적인 새 질문은 원문 유지
    standalone = rag.rewrite_query_with_history("신입 사원 연차 규정은 몇 일인가요?", history)
    assert standalone == "신입 사원 연차 규정은 몇 일인가요?"


def test_rewrite_query_with_history_llm_fallback(monkeypatch):
    class _BrokenLLM:
        def chat(self, system: str, user: str) -> str:
            raise RuntimeError("offline")

    monkeypatch.setattr(rag, "get_llm", lambda: _BrokenLLM())
    history = [{"role": "user", "text": "보안 점검 체크리스트 알려줘"}]
    out = rag.rewrite_query_with_history("그거 담당자는?", history, use_llm=True)
    assert "보안" in out and "담당자는?" in out


def test_retrieve_with_retry_widens_on_low_confidence(monkeypatch):
    calls: list[tuple[str, int]] = []

    def _fake_search(q, mode="hybrid", size=5, roles=None):
        calls.append((q, size))
        if len(calls) == 1:
            return [{"id": "weak#0", "filename": "weak.md", "text": "약한 매칭", "score": 0.12}]
        return [
            {"id": "strong#0", "filename": "strong.md", "text": "정확한 근거", "score": 0.88},
            {"id": "weak#0", "filename": "weak.md", "text": "약한 매칭", "score": 0.12},
        ]

    monkeypatch.setattr(rag, "search", _fake_search)
    monkeypatch.setattr(rag, "extract_keywords", lambda q: "매출 보고서")

    hits, retried = rag.retrieve_with_retry("3분기 매출 보고서 담당자는?", size=2, min_score=0.25)
    assert retried is True
    assert len(calls) == 2
    assert hits[0]["id"] == "strong#0"
    assert hits[0]["score"] == 0.88


def test_ask_endpoint_exposes_rewritten_query(monkeypatch):
    monkeypatch.setenv("DOXA_API_AUTH_ENABLED", "false")
    get_settings.cache_clear()

    seen_queries: list[str] = []
    monkeypatch.setattr(rag, "list_documents", lambda roles=None: [{"filename": "q3.md", "chunk_count": 1}])
    monkeypatch.setattr(rag, "extract_keywords", lambda q: "매출")
    monkeypatch.setattr(rag, "files_for_query", lambda kw, roles=None: [{"filename": "q3.md", "matches": 1}])

    def _fake_search(q, mode="hybrid", size=5, roles=None):
        seen_queries.append(q)
        return [{"id": "q3#0", "filename": "q3.md", "text": "3분기 매출 보고서 담당자는 김재무입니다.", "score": 0.91}]

    class _FakeLLM:
        def chat(self, system: str, user: str) -> str:
            return "담당자는 김재무입니다 [1]."

    monkeypatch.setattr(rag, "search", _fake_search)
    monkeypatch.setattr(rag, "get_llm", lambda: _FakeLLM())

    client = TestClient(create_app())
    hist = json.dumps([{"role": "user", "text": "3분기 매출 보고서 요약해줘"}], ensure_ascii=False)
    r = client.get("/ask", params={"q": "그거 담당자는?", "history": hist})
    assert r.status_code == 200
    body = r.json()
    assert body["question"] == "그거 담당자는?"
    assert "3분기" in body["rewritten_query"]
    assert body["retrieval_retried"] is False
    assert seen_queries and "3분기" in seen_queries[0]
    get_settings.cache_clear()


# ─────────────────────────── 4. 인라인 인용 하이라이트 검증 패널 ───────────────────────────


def test_citation_verification_panel_highlights_acl_and_connector():
    entry = {
        "filename": "notion/company-wiki/finance/q3_report.md",
        "text": "3분기 매출은 142억 원이며 <script>alert(1)</script> 담당자는 김재무입니다.",
        "score": 0.943,
        "department": "finance",
        "access_roles": ["finance", "admin"],
    }
    assert infer_connector_source(entry["filename"]) == ("Notion Export", "company-wiki")
    assert infer_connector_source("slack/hr-alerts/2025-10-01.md") == ("Slack Export", "#hr-alerts")
    assert find_matched_terms(entry["text"], "매출 김재무 없는단어") == ["매출", "김재무"]

    panel = render_citation_verification_panel_html(
        entry,
        index=1,
        query="매출 김재무",
        msg_id=5,
        active=True,
    )
    assert "원문 근거 하이라이트 검증 패널" in panel
    assert 'id="verify-5-1"' in panel
    assert "<mark>매출</mark>" in panel
    assert "<mark>김재무</mark>" in panel
    assert "Notion Export" in panel
    assert "🏢 finance" in panel
    assert "🔐 finance" in panel
    assert "<script>" not in panel

    linked = linkify_citations_html("담당자는 김재무입니다 [1].", msg_id=5)
    assert 'data-verify-target="verify-5-1"' in linked

    inspector = render_citation_inspector_html(
        sources=[entry],
        citations=[
            {
                "index": 1,
                "chunk_id": "q3#0",
                "filename": entry["filename"],
                "snippet": entry["text"],
                "score": 0.943,
            }
        ],
        query="매출 김재무",
        msg_id=5,
    )
    assert "원문 근거 하이라이트 검증 패널" in inspector
    assert 'id="verify-group-5"' in inspector
    assert 'data-verify-target="verify-5-1"' in inspector


# ─────────────────────────── 5. Codex P1/P2 리뷰 회귀 테스트 ───────────────────────────


def test_p1_root_folder_name_resolves_acl_directly(tmp_path):
    """루트 디렉터리 자체가 부서명(/shared/finance)인 경우에도 ACL이 finance로 매핑되어야 한다."""
    finance_root = tmp_path / "shared" / "finance"
    finance_root.mkdir(parents=True)
    (finance_root / "q4_budget.md").write_text("4분기 예산안", encoding="utf-8")

    connector = LocalFolderConnector(finance_root)
    docs = connector.discover()
    assert len(docs) == 1
    assert docs[0].department == "finance"
    assert docs[0].acl_groups == ["finance", "admin"]


def test_p1_slack_workspaces_namespace_filenames_without_collision(tmp_path):
    """서로 다른 두 Slack 워크스페이스의 동일 채널·날짜 파일이 덮어쓰기되지 않아야 한다."""
    for ws in ("ws-alpha", "ws-beta"):
        ch = tmp_path / ws / "general"
        ch.mkdir(parents=True)
        (ch / "2025-10-01.json").write_text(
            json.dumps([{"user": "U1", "text": f"{ws} 공지", "ts": "1759276800.0"}]),
            encoding="utf-8",
        )

    alpha_docs = SlackExportConnector(tmp_path / "ws-alpha", source_name="ws-alpha").discover()
    beta_docs = SlackExportConnector(tmp_path / "ws-beta", source_name="ws-beta").discover()
    assert alpha_docs[0].filename == "slack/ws-alpha/general/2025-10-01.md"
    assert beta_docs[0].filename == "slack/ws-beta/general/2025-10-01.md"
    assert alpha_docs[0].filename != beta_docs[0].filename
    assert infer_connector_source(alpha_docs[0].filename) == ("Slack Export", "ws-alpha · #general")


def test_p2_notion_same_title_pages_keep_unique_identity(tmp_path):
    """같은 제목의 Notion 페이지 두 개가 서로 다른 32-hex ID로 충돌 없이 색인되어야 한다."""
    ws = tmp_path / "notion_dup"
    ws.mkdir()
    (ws / "회의록 0123456789abcdef0123456789abcdef.md").write_text("1차 회의록", encoding="utf-8")
    (ws / "회의록 fedcba9876543210fedcba9876543210.md").write_text("2차 회의록", encoding="utf-8")

    docs = NotionExportConnector(ws, source_name="wiki").discover()
    assert len(docs) == 2
    assert docs[0].filename != docs[1].filename
    assert {d.title for d in docs} == {"회의록"}


def test_p2_multiturn_third_turn_skips_followup_anchor():
    """3턴째 후속 질문('기한은?')이 2턴째 후속 질문('그거 담당자는?')을 건너뛰고 원 주제를 유지한다."""
    history = [
        {"role": "user", "text": "3분기 매출 보고서 요약해줘"},
        {"role": "assistant", "text": "3분기 매출은 142억 원입니다."},
        {"role": "user", "text": "그거 담당자는?"},
        {"role": "assistant", "text": "담당자는 김재무입니다."},
    ]
    rewritten = rag.rewrite_query_with_history("기한은?", history)
    assert "3분기" in rewritten and "매출" in rewritten and "기한은?" in rewritten


def test_p2_sync_incremental_reconciles_deleted_documents(tmp_path):
    """소스에서 삭제된 문서를 dry-run에서 보고하고 실제 sync 시 delete_fn + SyncState에서 제거한다."""
    docs_root = tmp_path / "docs"
    docs_root.mkdir()
    keep_doc = docs_root / "keep.md"
    gone_doc = docs_root / "gone.md"
    keep_doc.write_text("유지 문서", encoding="utf-8")
    gone_doc.write_text("삭제될 문서", encoding="utf-8")

    state_file = tmp_path / "state.json"
    state = SyncState(state_file)
    connector = LocalFolderConnector(docs_root, source_name="team-docs")

    # 다른 커넥터의 레코드는 영향받지 않아야 함
    state.records["other:source:doc.md"] = {
        "content_hash": "abc",
        "filename": "other/doc.md",
        "connector_type": "notion_export",
        "source_name": "other-ws",
        "department": None,
        "acl_groups": ["public"],
    }

    r1 = connector.sync_incremental(
        state,
        dry_run=False,
        ingest_fn=lambda d: {"filename": d.filename, "chunk_count": 1},
    )
    assert r1.added == 2
    assert r1.deleted == 0

    gone_doc.unlink()
    deleted_filenames: list[str] = []

    # dry-run은 delete_fn을 호출하거나 상태를 변경하지 않고 삭제 예정 1건만 보고
    r_dry = connector.sync_incremental(
        state,
        dry_run=True,
        delete_fn=lambda fn: deleted_filenames.append(fn),
    )
    assert r_dry.deleted == 1
    assert deleted_filenames == []
    assert "local:team-docs:gone.md" in state.records

    # 실제 sync 시 delete_fn 호출 + state에서 제거 (다른 소스는 유지)
    r_del = connector.sync_incremental(
        state,
        dry_run=False,
        delete_fn=lambda fn: deleted_filenames.append(fn),
    )
    assert r_del.deleted == 1
    assert r_del.skipped == 1
    assert deleted_filenames == ["local/team-docs/gone.md"]
    assert "local:team-docs:gone.md" not in state.records
    assert "other:source:doc.md" in state.records


def test_p2_hidden_directories_excluded_in_local_and_notion(tmp_path):
    """`.archive/`, `.ipynb_checkpoints/`, `.git/` 등 숨김 디렉터리 하위 파일은 수집에서 제외한다."""
    root = tmp_path / "repo"
    (root / ".archive").mkdir(parents=True)
    (root / ".ipynb_checkpoints").mkdir(parents=True)
    (root / ".git").mkdir(parents=True)
    (root / "visible.md").write_text("정상 문서", encoding="utf-8")
    (root / ".archive" / "old.md").write_text("보관 문서", encoding="utf-8")
    (root / ".ipynb_checkpoints" / "draft.md").write_text("임시 문서", encoding="utf-8")
    (root / ".git" / "config.md").write_text("깃 설정", encoding="utf-8")

    local_docs = LocalFolderConnector(root, source_name="repo").discover()
    assert [d.filename for d in local_docs] == ["local/repo/visible.md"]

    notion_docs = NotionExportConnector(root, source_name="repo").discover()
    assert [d.filename for d in notion_docs] == ["notion/repo/visible.md"]


def test_p2_cp949_korean_text_fallback_preserves_content(tmp_path):
    """CP949 인코딩의 한글 CSV/TXT 문서가 깨지지 않고 정상 디코딩되어야 한다."""
    docs_root = tmp_path / "cp949_docs"
    docs_root.mkdir()
    sample = "부서,매출액\n재무팀,142억원\n"
    (docs_root / "sales.csv").write_bytes(sample.encode("cp949"))

    docs = LocalFolderConnector(docs_root, source_name="legacy").discover()
    assert len(docs) == 1
    assert "재무팀,142억원" in docs[0].content
    assert "\ufffd" not in docs[0].content
