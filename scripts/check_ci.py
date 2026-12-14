"""CI's exact offline acceptance sequence. No real subjects or network scans."""
from pathlib import Path
import json
import subprocess
import shutil
import sys
import tempfile


def main():
    root=Path(__file__).resolve().parents[1]
    node=shutil.which('node')
    if not node:
        raise RuntimeError('Node.js is required for the UI checks; install Node.js 22 or newer before running this verifier.')
    def run(*arguments):
        command=[sys.executable,*map(str,arguments)]
        print('RUN '+subprocess.list2cmdline(command),flush=True)
        subprocess.run(command,cwd=root,check=True)
    run('-m','unittest','discover','-s','tests','-v')
    for script in ('test_ui.cjs','test_profile_review.cjs','test_deep_dive_ui.cjs',
                   'test_scan_recovery.cjs','test_email_ui.cjs'):
        command=[node,str(root/'scripts'/script)]
        print('RUN '+subprocess.list2cmdline(command),flush=True)
        subprocess.run(command,cwd=root,check=True)
    with tempfile.TemporaryDirectory(prefix='unincognito-ci-') as directory:
        data=Path(directory)
        run('-m','unincognito','--data',data,'seed','--fixtures','fixtures')
        run('-m','unincognito','--data',data,'evaluate','--truth','fixtures/ground-truth.synthetic.json',
            '--mode','offline','--cache','fixtures/synthetic','--out',data/'evaluation')
        # The evaluator itself writes its evidence/metrics artifacts. This
        # runner enforces that at least the report exists rather than treating
        # a successful process with no output as proof.
        files=sorted(str(path.relative_to(data)) for path in (data/'evaluation').rglob('*') if path.is_file())
        if not files:raise RuntimeError('Evaluator produced no artifacts')
        print(json.dumps(dict(scope='Synthetic offline CI evaluation; no cohort-study claim',artifacts=files),indent=2),flush=True)


if __name__=='__main__':main()
