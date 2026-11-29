"""What the screen `chat` needs from whoever mounts it: until each piece moves, the v1 names it
still uses — this Protocol is their exact inventory. Today the host is the v1 (`app/pages/chat_page_host.py`)."""
from __future__ import annotations

from typing import Any, Protocol


class ChatHost(Protocol):
    __test__ = False

    ARTIFACTS: Any     # v1 `core.ARTIFACTS`
    LLMError: Any     # v1 `llm.LLMError`
    MAX_DATASET_BYTES: Any     # v1 `core.MAX_DATASET_BYTES`
    PathError: Any     # v1 `core.PathError`
    STATUS_LABEL: Any     # v1 `common.STATUS_LABEL`
    _history_project: Any     # v1 `workspace._history_project`
    assistant_reply: Any     # v1 `llm.assistant_reply`
    build_case: Any     # v1 `workspace.build_case`
    build_multi_report_data: Any     # v1 `evidence_report.build_multi_report_data`
    capture_screenshot: Any     # v1 `common.capture_screenshot`
    draft_from_case: Any     # v1 `workspace.draft_from_case`
    dynamic_variable_chips: Any     # v1 `widgets.dynamic_variable_chips`
    ensure_environment_for_url: Any     # v1 `core.ensure_environment_for_url`
    environment_for_project: Any     # v1 `core.environment_for_project`
    execute_api: Any     # v1 `core.execute_api`
    exploration_tree_for_case: Any     # v1 `core.exploration_tree_for_case`
    extract_path: Any     # v1 `core.extract_path`
    get: Any     # v1 `core.get`
    get_active_project_id: Any     # v1 `core.get_active_project_id`
    get_adapter: Any     # v1 `assistant_memory.get_adapter`
    judge_conversation: Any     # v1 `llm.judge_conversation`
    kv_rows: Any     # v1 `widgets.kv_rows`
    list_items: Any     # v1 `core.list_items`
    list_project_items: Any     # v1 `core.list_project_items`
    list_projects: Any     # v1 `core.list_projects`
    new_draft: Any     # v1 `workspace.new_draft`
    notify_via_client: Any     # v1 `common.notify_via_client`
    open_evidence_in_new_tab: Any     # v1 `common.open_evidence_in_new_tab`
    parse_dataset_file: Any     # v1 `core.parse_dataset_file`
    pending_branches: Any     # v1 `core.pending_branches`
    render_evidence: Any     # v1 `common.render_evidence`
    render_evidence_html: Any     # v1 `evidence_report.render_evidence_html`
    save: Any     # v1 `core.save`
    save_dataset: Any     # v1 `core.save_dataset`
    save_evidence_file: Any     # v1 `core.save_evidence_file`
    save_exploration_tree: Any     # v1 `core.save_exploration_tree`
    save_suite: Any     # v1 `core.save_suite`
    set_path: Any     # v1 `core.set_path`
    show_run: Any     # v1 `common.show_run`
    start_screen_recording: Any     # v1 `common.start_screen_recording`
    status: Any     # v1 `llm.status`
    stop_screen_recording: Any     # v1 `common.stop_screen_recording`
    suggest_next_turn: Any     # v1 `llm.suggest_next_turn`
    suite_steps: Any     # v1 `core.suite_steps`
    uid: Any     # v1 `core.uid`


_host: ChatHost | None = None


def set_host(value: ChatHost) -> None:
    global _host
    _host = value


def host() -> ChatHost:
    if _host is None:
        raise RuntimeError('La pantalla chat no tiene anfitrión: móntala desde quien la aloja (hoy, la v1)')
    return _host
