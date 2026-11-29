"""The v1 hosts `feid_quality.entrypoints.web.exploration.chat`: it forwards every v1 name the screen uses and registers its
routes. Everything here disappears with `app/`."""
from feid_quality.entrypoints.web.exploration import chat_host as _host
from feid_quality.entrypoints.web.shared import screen_capture

from .. import assistant_memory, core, evidence_report, llm, workspace
from . import common  # noqa: F401
from feid_quality.entrypoints.web.materialization import widgets  # noqa: F401


def _v1(value):
    """A plain function becomes a static method; modules, classes and constants stay as they are."""
    import types
    return staticmethod(value) if isinstance(value, types.FunctionType) else value


class V1ChatHost:
    ARTIFACTS = _v1(core.ARTIFACTS)
    LLMError = _v1(llm.LLMError)
    MAX_DATASET_BYTES = _v1(core.MAX_DATASET_BYTES)
    PathError = _v1(core.PathError)
    STATUS_LABEL = _v1(common.STATUS_LABEL)
    _history_project = _v1(workspace._history_project)
    assistant_reply = _v1(llm.assistant_reply)
    build_case = _v1(workspace.build_case)
    build_multi_report_data = _v1(evidence_report.build_multi_report_data)
    capture_screenshot = _v1(screen_capture.screenshot)
    draft_from_case = _v1(workspace.draft_from_case)
    dynamic_variable_chips = _v1(widgets.dynamic_variable_chips)
    ensure_environment_for_url = _v1(core.ensure_environment_for_url)
    environment_for_project = _v1(core.environment_for_project)
    execute_api = _v1(core.execute_api)
    exploration_tree_for_case = _v1(core.exploration_tree_for_case)
    extract_path = _v1(core.extract_path)
    get = _v1(core.get)
    get_active_project_id = _v1(core.get_active_project_id)
    get_adapter = _v1(assistant_memory.get_adapter)
    judge_conversation = _v1(llm.judge_conversation)
    kv_rows = _v1(widgets.kv_rows)
    list_items = _v1(core.list_items)
    list_project_items = _v1(core.list_project_items)
    list_projects = _v1(core.list_projects)
    new_draft = _v1(workspace.new_draft)
    notify_via_client = _v1(common.notify_via_client)
    open_evidence_in_new_tab = _v1(common.open_evidence_in_new_tab)
    parse_dataset_file = _v1(core.parse_dataset_file)
    pending_branches = _v1(core.pending_branches)
    render_evidence = _v1(common.render_evidence)
    render_evidence_html = _v1(evidence_report.render_evidence_html)
    save = _v1(core.save)
    save_dataset = _v1(core.save_dataset)
    save_evidence_file = _v1(core.save_evidence_file)
    save_exploration_tree = _v1(core.save_exploration_tree)
    save_suite = _v1(core.save_suite)
    set_path = _v1(core.set_path)
    show_run = _v1(common.show_run)
    start_screen_recording = _v1(screen_capture.start_recording)
    status = _v1(llm.status)
    stop_screen_recording = _v1(screen_capture.stop_recording)
    suggest_next_turn = _v1(llm.suggest_next_turn)
    suite_steps = _v1(core.suite_steps)
    uid = _v1(core.uid)


_host.set_host(V1ChatHost())
from feid_quality.entrypoints.web.exploration import chat  # noqa: E402  (after the host: it may read it at import)

