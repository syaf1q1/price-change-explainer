# Developing

Users install the program from the Releases page (see [README.md](README.md)). This page is for developers.

## Get the code

```powershell
git clone https://github.com/<your-username>/price-change-explainer.git
cd price-change-explainer
```

To suggest a change to someone else's copy: fork it on GitHub, clone your fork, work on a branch and open a pull request.

## Run from source (Windows PowerShell)

Needs **Python 3.12** (64-bit). No Docker, no database.

1. Create a virtual environment and install the packages:

   ```powershell
   py -3.12 -m venv .venv
   .\.venv\Scripts\Activate.ps1
   python -m pip install -r requirements-dev.txt
   ```

2. Copy the settings template and fill in your AI key. Never share or commit `.env`:

   ```powershell
   Copy-Item .env.example .env
   ```

3. Point it at the data. Either the legacy system's folders:

   ```
   PCE_EXPORTS_DIR=C:\path\to\Capstone1_student\exports
   PCE_COMPANY_DIR=C:\path\to\Capstone1_student\company_files
   ```

   or the small sample in this repository: `PCE_USE_SAMPLE=1`.

4. Start the page and open http://127.0.0.1:8765:

   ```powershell
   $env:PYTHONPATH = "src"; python -m pce serve
   ```

Command-line use (same code):

```powershell
$env:PYTHONPATH = "src"
python -m pce list    --exports sample_data\exports --company sample_data\company_files
python -m pce explain 200001 --exports sample_data\exports --company sample_data\company_files          # with AI
python -m pce explain 200001 --no-ai --exports sample_data\exports --company sample_data\company_files  # without AI
python -m pce clean   --exports sample_data\exports --company sample_data\company_files --out clean_data
```

Re-cut the sample from the full legacy files (never by hand):

```powershell
python sample_data\make_sample.py --exports C:\path\to\exports --company C:\path\to\company_files
```

## Tests

```powershell
python -m pytest -q
```

The tests never call the AI service: [tests/test_explain.py](tests/test_explain.py) uses a stand-in model, so they cost
nothing and need no key. GitHub Actions runs them on every push ([.github/workflows/ci.yml](.github/workflows/ci.yml)).

## Evaluation (calls the AI, costs a few cents)

```powershell
$env:PCE_LOG_DIR = "logs"
python eval\run_eval.py --exports C:\path\to\exports --company C:\path\to\company_files --models gpt-4.1-mini,gpt-5.6-luna
```

Results go to `submission/eval_results.json`; the calls go to `logs/run_log.jsonl`. See [submission/evaluation.md](submission/evaluation.md).

## Build the installer

The installer is built **on Windows** (PyInstaller does not cross-compile). Normally GitHub Actions does it: push a tag
and [.github/workflows/release.yml](.github/workflows/release.yml) builds `PriceChangeExplainer-Setup-<version>.exe` on a
Windows runner and attaches it to the GitHub Release.

```powershell
git tag v1.0.0
git push origin v1.0.0
```

By hand (needs [Inno Setup 6](https://jrsoftware.org/isinfo.php)):

```powershell
pyinstaller installer\pce.spec --noconfirm
& "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe" /DAppVersion=1.0.0 installer\setup.iss
```

The result is in `dist\`. Test it on a clean Windows 10/11 machine with no Python, Node.js or Docker (see the checklist
in the course's SUBMISSION.md section 7). The build contains no key, no `.env`, no logs, no tests and only the small
sample data; the release workflow checks the build for `.env` files and `sk-` keys.

## Working rules

- Work on a branch and merge through a pull request; commit small.
- Never commit `.env`, installer files, a key or the company's files. Before you push, both must print nothing:

  ```powershell
  git ls-files | Select-String -Pattern '(^|/)\.env$'
  ```

  ```powershell
  git grep -n -I -E "sk-[A-Za-z0-9_-]{20,}"
  ```

- A pull request says what changed and how you checked it. If you change an endpoint, port or permission,
  update [ARCHITECTURE.md](ARCHITECTURE.md) in the same pull request.

## Where things live

| To change ... | Edit |
| --- | --- |
| The AI prompt (bump the `# version:` line) | [prompts/explain_v1.md](prompts/explain_v1.md) |
| How the AI answer is checked, the fallback answer, theme sums | [src/pce/explain.py](src/pce/explain.py) |
| AI client, timeout, retries, daily cap, run log | [src/pce/llm.py](src/pce/llm.py) |
| Reading the SAP reports | [src/pce/sap.py](src/pce/sap.py) |
| Reading price-list layouts (column names) | [src/pce/pricelists.py](src/pce/pricelists.py) `ROLES` |
| Reading the old BOM sheets | [src/pce/oldbom.py](src/pce/oldbom.py) |
| Supplier name matching | [src/pce/suppliers.py](src/pce/suppliers.py) |
| The costing rule (SAP's average-of-suppliers rule) | [src/pce/costing.py](src/pce/costing.py) |
| Comparison and attribution | [src/pce/compare.py](src/pce/compare.py) |
| Remark quality and themes (known phrases, keywords, injection patterns) | [src/pce/remarks.py](src/pce/remarks.py) |
| File type and size limits | [src/pce/filesafety.py](src/pce/filesafety.py) |
| Pages, endpoints, security headers, local-only checks | [src/pce/app.py](src/pce/app.py), [src/pce/templates/](src/pce/templates), [src/pce/static/](src/pce/static) |
| Settings names and where they are read | [src/pce/config.py](src/pce/config.py), [.env.example](.env.example) |
| Installer | [installer/pce.spec](installer/pce.spec), [installer/setup.iss](installer/setup.iss), [.github/workflows/release.yml](.github/workflows/release.yml) |
| Architecture diagram | [docs/make_diagram.py](docs/make_diagram.py) (needs matplotlib) |
