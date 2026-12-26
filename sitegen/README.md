# sitegen_calm: Slash Guide live build, Calm design (2026-12-18)
Run from the project root: `python3 sitegen_calm/build.py` -> work/site-calm/ (built in work/.site-calm-building, then swapped in).
Forked from sitegen_lib/ (left unchanged as the library-era reference; pre-Calm backup in sitegen_lib_bak_pre_calm/).
Data: same sources as sitegen_lib (work/research/final_prompts.json etc.), plus short titles from work/epic/calm-live/short_titles.json (env SG_SHORT_TITLES) and real answers from calm_answers.json (rebuild with `python3 sitegen_calm/make_answers.py`).
Assets: calm.css and calm.js are copied to assets/. robots.txt keeps Disallow: /next/.
QA: work/qa/calm_live_check.py (static), calm_live_func.js (every page in a browser), calm_live_interact.js (crawl, copy, search), calm_live_shots.js (screenshots).
Deploy: rsync work/site-calm/ into the sg-deploy clone, keeping .git, CNAME, README.md, next/, sitegen/, editions/ and the old assets/app.js + assets/style.css.

## v3 (live 2026-12-26)
Hero "Prompt shortcuts for everyday jobs." with a generated prompt count, compact demo, search placeholder "What do you need help with?", and a "Use this often?" phone shortcut step on every prompt page (shortcut.py builds the ";cmd" version ending "Here is my text:"). How to use and Grill me use ";" codes. Pre-v3 generator backup: sitegen_calm_bak_pre_v3/. Rollback tag: pre-v3-2026-12-26.
