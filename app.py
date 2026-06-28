"""IEEE Survey Dashboard — Streamlit frontend."""

from __future__ import annotations

import streamlit as st

from config import JOURNALS, STATUS_FLAG, STATUS_READ, STATUS_UNREAD, VALID_STATUSES
from data_collector import collect_and_process, run_ai_for_paper
from database import (
    count_papers_by_status,
    get_paper_by_id,
    get_papers_by_status,
    init_db,
    update_paper_keywords,
    update_paper_status,
)
from ieee_client import fetch_keywords_for_url

st.set_page_config(
    page_title="IEEE Survey Dashboard",
    page_icon="📚",
    layout="wide",
    initial_sidebar_state="expanded",
)

STATUS_LABELS = {
    STATUS_UNREAD: "未読 (Unread)",
    STATUS_READ: "既読 (Read)",
    STATUS_FLAG: "フラグ (Flag)",
}


def inject_custom_css() -> None:
    st.markdown(
        """
        <style>
        .keyword-badge {
            display: inline-block;
            background: #e8f4fd;
            color: #1565c0;
            padding: 0.15rem 0.5rem;
            border-radius: 1rem;
            font-size: 0.75rem;
            margin: 0.1rem 0.2rem 0.1rem 0;
        }
        .summary-box {
            background: #f8f9fa;
            border-left: 4px solid #1f77b4;
            padding: 1rem 1.25rem;
            border-radius: 0.25rem;
            margin: 1rem 0;
            white-space: pre-wrap;
        }
        .translation-box {
            background: #fff;
            border: 1px solid #dee2e6;
            padding: 1rem 1.25rem;
            border-radius: 0.25rem;
            margin: 1rem 0;
            line-height: 1.8;
            white-space: pre-wrap;
        }
        .abstract-box {
            background: #f5f5f5;
            border: 1px solid #dee2e6;
            padding: 1rem 1.25rem;
            border-radius: 0.25rem;
            margin: 1rem 0;
            line-height: 1.7;
            white-space: pre-wrap;
        }
        div[data-testid="stSidebar"] {
            min-width: 280px;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def ensure_keywords(paper: dict) -> tuple[dict, bool]:
    """Fetch and persist keywords when missing from the database."""
    if paper.get("keywords", "").strip():
        return paper, False

    keywords = fetch_keywords_for_url(paper.get("url", ""))
    if keywords:
        update_paper_keywords(paper["id"], keywords)
        paper = dict(paper)
        paper["keywords"] = keywords
        return paper, True
    return paper, False


def render_keyword_badges(keywords: str) -> None:
    if not keywords or not keywords.strip():
        st.caption("キーワード: なし")
        return
    badges = " ".join(
        f'<span class="keyword-badge">{kw.strip()}</span>'
        for kw in keywords.split(",")
        if kw.strip()
    )
    st.markdown(f"**キーワード:** {badges}", unsafe_allow_html=True)


def select_paper(paper_id: int) -> None:
    st.session_state.selected_paper_id = paper_id


def run_collection() -> None:
    log_box = st.empty()

    def progress(message: str) -> None:
        log_box.info(message)

    stats = collect_and_process(progress_callback=progress)
    st.success(
        f"収集完了 — 取得: {stats['fetched']} 件 / "
        f"新規保存: {stats['saved']} 件 / "
        f"スキップ: {stats['skipped_existing']} 件 / "
        f"失敗: {stats['failed']} 件"
    )


def render_paper_list(papers: list[dict]) -> None:
    if not papers:
        st.info("この条件の論文はありません。サイドバーから「最新号を取得」を実行してください。")
        return

    selected_id = st.session_state.get("selected_paper_id")

    for paper in papers:
        paper_id = paper["id"]
        is_selected = paper_id == selected_id
        label = paper["title"][:120] + ("..." if len(paper["title"]) > 120 else "")

        st.button(
            label,
            key=f"paper_btn_{paper_id}",
            use_container_width=True,
            type="primary" if is_selected else "secondary",
            on_click=select_paper,
            args=(paper_id,),
        )

        pub_date = paper.get("published_date") or "日付不明"
        vol_issue = ""
        if paper.get("volume") and paper.get("issue"):
            vol_issue = f"Vol.{paper['volume']} No.{paper['issue']}  |  "
        st.caption(f"📅 {pub_date}  |  {vol_issue}🏷️ {paper.get('keywords', '')[:60] or 'キーワードなし'}")

        st.divider()


def render_paper_detail(paper: dict) -> None:
    paper, keywords_updated = ensure_keywords(paper)
    if keywords_updated:
        st.rerun()

    st.subheader(paper["title"])

    col1, col2 = st.columns([2, 1])
    with col1:
        st.markdown(f"**掲載誌:** {paper['journal']}")
        if paper.get("authors"):
            st.markdown(f"**著者:** {paper['authors']}")
    with col2:
        st.markdown(f"**公開日:** {paper.get('published_date') or '不明'}")
        if paper.get("volume") and paper.get("issue"):
            st.markdown(f"**号:** Vol.{paper['volume']} No.{paper['issue']}")

    render_keyword_badges(paper.get("keywords", ""))

    if paper.get("url"):
        st.markdown(f"[🔗 IEEE Xplore で原文を開く]({paper['url']})")

    st.markdown("---")

    action_cols = st.columns(3)
    paper_id = paper["id"]
    current_status = paper["status"]

    with action_cols[0]:
        if current_status != STATUS_READ:
            if st.button("✅ 既読にする", key=f"read_{paper_id}", use_container_width=True):
                update_paper_status(paper_id, STATUS_READ)
                st.rerun()
    with action_cols[1]:
        if current_status != STATUS_FLAG:
            if st.button("🚩 フラグする", key=f"flag_{paper_id}", use_container_width=True):
                update_paper_status(paper_id, STATUS_FLAG)
                st.rerun()
    with action_cols[2]:
        if current_status != STATUS_UNREAD:
            if st.button("↩️ 未読に戻す", key=f"unread_{paper_id}", use_container_width=True):
                update_paper_status(paper_id, STATUS_UNREAD)
                st.rerun()

    has_ai = bool((paper.get("japanese_translation") or "").strip()) and bool(
        (paper.get("japanese_summary") or "").strip()
    )
    ai_label = "🔄 AI要約を再生成" if has_ai else "🤖 AI要約を生成"
    if st.button(ai_label, key=f"ai_{paper_id}", use_container_width=True, type="primary"):
        with st.spinner("Gemini で日本語訳・要約を生成中..."):
            try:
                run_ai_for_paper(paper_id, force=has_ai)
                st.rerun()
            except ValueError as exc:
                st.error(str(exc))
            except RuntimeError as exc:
                st.error(f"AI 処理に失敗しました: {exc}")

    st.markdown("### 🌐 日本語訳（全文）")
    translation = paper.get("japanese_translation") or ""
    if translation:
        st.markdown(
            f'<div class="translation-box">{translation}</div>',
            unsafe_allow_html=True,
        )
    else:
        st.warning("日本語訳がまだ生成されていません。上の「AI要約を生成」ボタンを押してください。")

    st.markdown("### 📄 英語アブストラクト（原文）")
    abstract = paper.get("abstract_en") or ""
    if abstract:
        st.markdown(
            f'<div class="abstract-box">{abstract}</div>',
            unsafe_allow_html=True,
        )
    else:
        st.warning("英語アブストラクトがありません。")

    st.markdown("### 📝 AI要約（日本語）")
    summary = paper.get("japanese_summary") or ""
    if summary:
        st.markdown(f'<div class="summary-box">{summary}</div>', unsafe_allow_html=True)
    else:
        st.warning("AI要約がまだ生成されていません。上の「AI要約を生成」ボタンを押してください。")


def main() -> None:
    inject_custom_css()
    init_db()

    st.title("📚 IEEE Survey Dashboard")
    st.caption(
        "モータドライブ・パワーエレクトロニクス分野の IEEE Transaction 論文サーベイツール"
    )

    with st.sidebar:
        st.header("データ収集")
        st.caption("4つの Transaction それぞれの最新号から論文メタデータを取得します。")
        if st.button("📥 最新号を取得", use_container_width=True, type="primary"):
            with st.spinner("論文を収集中..."):
                run_collection()

        st.divider()
        st.header("フィルター")

        journal_options = [journal["name"] for journal in JOURNALS]
        journal_labels = {
            journal["name"]: f"{journal['short']} — {journal['name']}"
            for journal in JOURNALS
        }
        selected_journal = st.radio(
            "Transaction",
            options=journal_options,
            format_func=lambda name: journal_labels[name],
            index=0,
        )

        counts = count_papers_by_status(journal=selected_journal)
        status = st.radio(
            "ステータス",
            options=list(VALID_STATUSES),
            format_func=lambda s: f"{STATUS_LABELS[s]} ({counts.get(s, 0)})",
            index=0,
        )

        st.divider()
        if st.button("🔄 画面を更新", use_container_width=True):
            st.rerun()

    papers = get_papers_by_status(status, journal=selected_journal)
    journal_meta = next(j for j in JOURNALS if j["name"] == selected_journal)

    if "selected_paper_id" not in st.session_state:
        st.session_state.selected_paper_id = papers[0]["id"] if papers else None

    paper_ids = {p["id"] for p in papers}
    if st.session_state.selected_paper_id not in paper_ids:
        st.session_state.selected_paper_id = papers[0]["id"] if papers else None

    list_col, detail_col = st.columns([1, 2], gap="medium")

    with list_col:
        st.markdown(f"#### {journal_meta['short']} — {STATUS_LABELS[status]} — {len(papers)} 件")
        render_paper_list(papers)

    with detail_col:
        if st.session_state.selected_paper_id is None:
            st.info("左のリストから論文を選択するか、サイドバーから最新号を取得してください。")
        else:
            paper = get_paper_by_id(st.session_state.selected_paper_id)
            if paper:
                render_paper_detail(paper)
            else:
                st.warning("論文が見つかりませんでした。")


if __name__ == "__main__":
    main()
