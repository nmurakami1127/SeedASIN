"""明示起動専用: 保存済みASINの登録を一度実行する。定期ログイン監視なし。"""
import os
import platform
from pathlib import Path
os.chdir(Path(__file__).resolve().parents[1])
if os.name == 'nt':
    platform.machine = lambda: os.environ.get('PROCESSOR_ARCHITECTURE', 'AMD64')
from db.session import SessionFactory
from workflow.config import load_config
from workflow.ports import RealPorts
from workflow.registration import register_saved
from contextlib import contextmanager
from tool_submission.preserve_originals import preserve_at_risk

def local_factory():
    if os.environ.get('SEEDASIN_APP_DATABASE_URL'):
        return SessionFactory.for_app_role()
    # 手元の既存Docker開発DB。秘密情報をログへ出さない。
    import importlib.util
    from sqlalchemy.engine import URL
    spec = importlib.util.spec_from_file_location('local_roles', Path('alembic/versions/0001_create_roles.py'))
    roles = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(roles)
    url = URL.create('postgresql+psycopg', username='app_role', password=roles._LOCAL_DEV_PASSWORDS['app_role'],
                     host='localhost', port=5432, database='seedasin')
    return SessionFactory(url.render_as_string(hide_password=False))

class RegistrationPorts(RealPorts):
    @contextmanager
    def tool_page(self):
        with super().tool_page() as page:
            read_log = page.read_log
            def preserving_read_log():
                entries = read_log()
                preserve_at_risk(page, entries, Path('exports/tool_submission/original_csv'))
                return entries
            page.read_log = preserving_read_log
            yield page

if __name__ == '__main__':
    ports = RegistrationPorts()
    try:
        cfg = load_config('config/workflow.json')
        fac = local_factory()
        print('【登録開始】1回5,000 ASINまでの保存済み入力を順に登録します（50,000件ごとの区切りなし）', flush=True)
        state = register_saved(cfg, fac, ports)
        for task in state.tasks.values():
            print(task.id, task.status, task.detail, flush=True)
    finally:
        ports.close()
