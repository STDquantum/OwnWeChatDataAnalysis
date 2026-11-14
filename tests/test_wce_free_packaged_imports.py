from pathlib import Path
import subprocess
import sys
import os

def test_free_backend_uses_packaged_modules_without_external_directory(tmp_path):
    env = os.environ.copy()
    env['WCE_FREE_DIR'] = str(tmp_path / 'does-not-exist')
    env['PYTHONPATH'] = str(Path(__file__).resolve().parents[1] / 'src')
    code = '''\nfrom pathlib import Path\nfrom wechat_decrypt_tool import wce_free_backend, wce_free_realtime\nroot = Path(wce_free_backend.__file__).resolve().parent\nfor module in (wce_free_backend.crypto, wce_free_realtime.crypto, wce_free_realtime.msgparse):\n    assert Path(module.__file__).resolve().parent == root\n'''
    subprocess.run([sys.executable, '-c', code], cwd=tmp_path, env=env, check=True)
