"""Exact old object export; never routes current execution through frozen C1."""
import json
import os
from pathlib import Path
import subprocess
import sys
import zipfile

from app.db.connection import connect_existing_database
from app.db.migrator import upgrade_database

PINNED='ff0165ed9121497ed969e3b45c575e1988a9b728'
TREE='e67b8f7795673d3576c3465c3e4651abb10a6862'
TABLES=('mind_context_calls','mind_context_uses','mind_context_checks',
        'mind_context_check_edges','mind_context_rechecks')


def install_history(test, *, pending=False):
    root=Path(__file__).resolve().parents[2];temp=Path(test.tmp.name)
    actual=subprocess.run(['git','rev-parse',PINNED+'^{tree}'],cwd=root,
        check=True,capture_output=True,text=True).stdout.strip()
    test.assertEqual(actual,TREE)
    archive=temp/'pinned-c1.zip';old=temp/'pinned-c1'
    subprocess.run(['git','archive','--format=zip','--output='+str(archive),PINNED,'backend'],
        cwd=root,check=True,capture_output=True)
    with zipfile.ZipFile(archive) as z:
        test.assertTrue(all(n.startswith('backend/') and '..' not in Path(n).parts for n in z.namelist()))
        z.extractall(old)
    test.c.close();test.path=temp/'pinned-c1.sqlite3'
    paths=[str(old/'backend'),str(old/'backend'/'tests')]+[
        p for p in os.environ.get('PYTHONPATH','').split(os.pathsep)
        if p and not Path(p).resolve().is_relative_to(root)]
    child=subprocess.run([sys.executable,'-B',str(Path(__file__).with_name('context_pinned_c1_worker.py')),str(test.path)]+(
        [('sealed' if pending=='sealed' else 'pending')] if pending else []),
        cwd=old/'backend',env={**os.environ,'PYTHONPATH':os.pathsep.join(paths),'PYTHONIOENCODING':'utf-8'},
        capture_output=True,text=True,encoding='utf-8',timeout=60)
    print('PINNED_C1_VERSION='+json.dumps(dict(commit=PINNED,tree=actual))+'\n'+child.stdout+child.stderr,flush=True)
    test.assertEqual(child.returncode,0,child.stderr)
    if pending:
        test.old_pending=json.loads(next(line.split('=',1)[1] for line in child.stdout.splitlines()
            if line.startswith('PINNED_C1_PENDING=')))
    test.c=connect_existing_database(test.path);test.addCleanup(test.c.close)
    before={t:[tuple(r) for r in test.c.execute('SELECT * FROM '+t+' ORDER BY 1,2')] for t in TABLES}
    test.assertEqual(upgrade_database(test.path).applied_versions,tuple(range(21,29)))
    for table,rows in before.items():
        current=[tuple(r) for r in test.c.execute('SELECT * FROM '+table+' ORDER BY 1,2')]
        if table=='mind_context_calls':
            test.assertTrue(all(r[-1] is None for r in current));current=[r[:-1] for r in current]
        test.assertEqual(current,rows,table)
    return before
