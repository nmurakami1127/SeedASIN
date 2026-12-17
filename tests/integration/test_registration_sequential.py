"""50,000 ASINを越えても単発の登録実行で続行する。実統合ツールへの接続なし。"""
from contextlib import contextmanager
from dataclasses import replace
import hashlib
from pathlib import Path

import pytest

from tests.integration.test_workflow import FakeToolPage, own  # noqa: F401
from tests.unit.test_tool_submission import item
from tool_submission.ledger import SubmissionLedger
from tool_submission.planner import write_plan
from workflow.config import config_from_dict
from workflow.registration import register_saved

pytestmark = pytest.mark.integration


def test_eleven_5000_inputs_finish_without_an_aggregate_batch(app_role_factory, tmp_path):
    cfg = config_from_dict({'lanes': {'US': {'origin_import': 1}},
        'submission_dir': str(tmp_path/'inputs'), 'state_dir': str(tmp_path/'collection'),
        'totals': {'max_submit_asins': 50000, 'max_new_submissions_per_direction': None},
        'daily': {'max_pages': None, 'max_submit_asins': None, 'max_new_submissions_per_direction': None}})
    ledger = SubmissionLedger(Path(cfg.submission_dir)/'ledger.jsonl')
    for n in range(11):
        body = ''.join(f'B{n:02d}{i:07d}\n' for i in range(5000)).encode()
        seller = f'AREGSEQ{n:06d}'
        it = replace(item(key=f'seq{n}', n=5000), collector_run_id=900000+n,
            source_id=900000+n, source_key=seller, memo=f'輸出_{seller}',
            input_file=str(tmp_path/'inputs'/f'seq{n}.csv'), input_sha256=hashlib.sha256(body).hexdigest())
        write_plan([it], [body], ledger)
    page = FakeToolPage(n_old=0)
    class Ports:
        @contextmanager
        def tool_page(self): yield page
    st = register_saved(cfg, app_role_factory, Ports())
    assert [t.status for t in st.tasks.values()] == ['DONE'] * 11
    assert page.submits == 11
    assert sum(t.result['asin_count'] for t in st.tasks.values()) == 55000
    assert all(e.state == 'LINKED' for e in ledger.all_states().values())
    register_saved(cfg, app_role_factory, Ports())
    assert page.submits == 11  # 再実行しても登録済みを再送しない


def test_new_unknown_is_isolated_and_next_input_is_sent(app_role_factory, tmp_path, own):
    from tests.integration.test_auto_registration_flow import _planned_world, AUTO0
    from tool_submission.runner import SubmitResponse
    class FirstUncertain(FakeToolPage):
        def submit(self, it, path):
            result = super().submit(it, path)
            return SubmitResponse(evidence={}) if self.submits == 1 else result
    cfg_extra = {'auto_registration': {**AUTO0['auto_registration'], 'continue_past_needs_human': True}}
    tool = FirstUncertain()
    w, ledger, keys = _planned_world(app_role_factory, tmp_path, cfg_extra=cfg_extra, tool=tool)
    register_saved(w.cfg, app_role_factory, w.ports)
    states = ledger.all_states()
    assert tool.submits == 2
    assert sorted(s.state for s in states.values()) == ['LINKED', 'UNKNOWN']
    uncertain = next(s for s in states.values() if s.state == 'UNKNOWN')
    assert uncertain.needs_human is not None and uncertain.attempts == 1
    register_saved(w.cfg, app_role_factory, w.ports)
    assert tool.submits == 2  # 確認待ちも登録済みも再送しない
