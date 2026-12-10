# Windows command performance

The starting implementation is commit `20ca134` (v0.7.0). The Windows
benchmark exercises the real Telegram handler with a local transport, the
task worker used by `dev_tool task`, and WAV audio sent through Link on loopback.
The five trials per command use Telegram, dev, Link, Telegram, and dev in that
order. The WAVs are synthesized locally with Windows speech.

```powershell
python scripts/bench_commands.py --repeats 5 --timeout 15 --images
python -m scripts.bench_report data/perf/baseline/runs.jsonl
```

Each task has a 15-second worker deadline for this benchmark. Deadline rows
retain the time already spent and count as censored failures. The first-action
mark records dispatch of a validated action tool. The first verified mark is
the first successful verifier verdict. App load excludes only instrumented
Windows launch and browser navigation spans.

The benchmark uses its own SQLite database and keeps screenshots and generated
WAVs under the ignored `data/perf` directory. The normal gate still checks every
tool call. A second check confines benchmark input and window changes to test
targets. The command about unsaved changes receives zero approval automatically.

## Baseline summary

- Completed attempts: 125. Deadline failures: 99.
- Matching tool evidence: 24/125 before visual review.
- Speech end to transcript: 437/700 ms p50/p95.
- Input to action dispatch: 1168/14417 ms p50/p95 among 47 attempts reaching an action.
- Whole-task time: 15023/15978 ms p50/p95.
- Overhead after measured load waits: 15022/15978 ms p50/p95.
- LLM call time on 99 model-dependent attempts: 14543/14924 ms p50/p95.

## Findings

1. Model-dependent attempts spent most of the 15 s deadline in planning and
   executor requests. The times include provider retries and fallback attempts.
2. Several simple button and compound requests missed the direct routes. This
   sent them to the multi-call planner. The protected benchmark rejects
   actions outside the disposable targets and gives no approval for discard.
3. Browser readiness can dominate the direct YouTube route. The first lofi
   attempt used zero LLM calls and spent about 15 s in the playback tool, of
   which 2.05 s was measured Edge navigation. Uninstrumented player readiness
   stays in overhead.

Windows screenshots confirmed the empty Notepad window, the exact hello in
Notepad and a playing YouTube recommendation. The first Downloads screenshot
showed a different foreground window despite a successful tool verdict.
The tool-evidence column is a screening result. Full visual correctness and
the 95% golden-set target require separate checks. The speech corpus used
locally synthesized Hinglish. Real handset and Telegram network delay were
outside this harness.

## Workstream replays

Matched Telegram-handler round, 25 cases each. Times include pauses and
deadline failures. Evidence counts also include checks that need visual review.

| Build | Wall p50 (ms) | Evidence | Cutoffs | Three apps wall / overhead (ms) |
| --- | ---: | ---: | ---: | ---: |
| Baseline, same round | 15022 | 6/25 | 19 | 15020 / 15020 |
| W1 skills and compiler | 1096 | 12/25 | 1 | 3188 / 2553 |
| W2 parallel executor | 551 | 12/25 | 1 | 827 / 219 |

W2 cleanup checked seven cases. The three app launches dispatched within 1 ms
of one another and had 176 ms overhead plus 610 ms app wait. Volume readback
took 122 ms wall time; the original W2 round measured 70 ms. Calculator and
YouTube dispatched at 40 and 188 ms. Calculator verified, but YouTube playback
missed the 15 s cutoff. The denied close request dispatched zero tools. The
Notepad screenshot showed `hello`. The Downloads screenshot showed the
previous foreground, so the folder reuse/foreground result needs rechecking.

| Speech path | Mock-phone WAVs | Transcript p50 / p95 (ms) | Tasks verified |
| --- | ---: | ---: | ---: |
| Baseline Local, same six cases | 6 | 478 / 700 | See cases |
| W3 Auto (Groq, warm local fallback) | 12 | 431 / 992 | 4/12 |
| W3 Local (Whisper Small int8) | 12 | 432 / 719 | 4/12 |

Transcript timings end when the PC has the transcription. Auto's cold
request accounted for the slowest sample. Several synthesized phrases were
recognized with wrong or missing words, so good STT timing alone did not
result in a verified action. Windows reported zero PC input devices.

| Live W4 case | Before (ms) | After (ms) | Observed outcome |
| --- | ---: | ---: | --- |
| File menu and Save As | 15000 cutoff | 2552 | Both controls dispatched, dialog visible |
| Start button | 15000 cutoff | 844 | Start menu visible |
| Edge scroll, native and isolated CDP | 1440 | 84 | Page offset changed |
| Calculator and YouTube, native and isolated CDP | 11371 | 7888 | Window and playback verified |

The replay hit the 15 s cutoff on the standalone lofi request with both
browser paths. Three repeat scrolls and the Edge toolbar menu encountered a
foreground failure in the native round. Native Calculator reported 84 from
UIA. The original independent screenshot sampling did not capture that case.

| Live W5 case | Before (ms) | After (ms) |
| --- | ---: | ---: |
| Three apps, wall | 786 | 556 |
| Downloads, wall / overhead | 402 / 402 | 1356 / 175 |
| Three scrolls | 1008, focus failed | 1014, verified |
| Edge menu | 1054, focus failed | 1087, verified |

Explorer's Downloads capture showed the expected folder in the foreground.
The warm index found 89 valid registered app IDs in 825 ms. A dev task opened
Paint and verified its window without an LLM call.

W6's protected text replay opened Google search results in 2795 ms and an
explicit new YouTube tab in 547 ms. In the W2 matched text round neither case
produced verified tool evidence. A request to save in Documents waited for
approval and dispatched zero tools. The default benchmark declines approvals.

Compiler probe on three explicit new app phrases, three trials each. Valid
programs increased from 3/9 to 7/9. Response p50 / p95 moved from 287 / 1464 ms
to 1069 / 2160 ms, including invalid responses. A dev-worker run of the same
Notepad phrase compiled and verified an existing Notepad window.
That live compiler example dispatched at 2277 ms and finished at 2921 ms.

## Final 125-run replay

Same 25 requests, five trials, same WAV corpus and 15 s worker cutoff. Use
python -m scripts.bench_report data/perf/final/runs.jsonl to regenerate the
per-case table. The table and verification notes are in [EVAL.md](EVAL.md).

| Metric | Baseline | Final |
| --- | ---: | ---: |
| Matching tool evidence | 24/125 | 77/125 |
| Worker cutoff | 99/125 | 3/125 |
| Whole-task p50 / p95 (ms) | 15023 / 15978 | 1267 / 10639 |
| Overhead after app waits p50 / p95 (ms) | 15022 / 15978 | 962 / 8759 |
| Action dispatch for attempts with a tool p50 / p95 (ms) | 1168 / 14417 | 27 / 314 |
| Local acknowledgement signal after text / transcript p50 / p95 (ms) | — | 3 / 23 |
| Mock-phone speech end to transcript p50 / p95 (ms) | 437 / 700 local | 488 / 750 Auto |

Verified simple actions had 815 / 1958 ms overhead and 0 / 308 ms measured app
load p50 / p95 across 48 runs. Known commands with a dispatched tool took 27 /
233 ms p50 / p95 to dispatch. Dispatch and application repaint are measured
separately. The three-app batch started all launches within 406 ms and finished
with 743 / 1381 ms overhead in four successful text trials. Calculator plus
YouTube dispatched both tools within 1375 ms in the text trials. The two
verified runs took 9332 / 9905 ms overhead because of playback waits.

The 77 tool matches break down to 36/50 Telegram-handler, 34/50 dev worker
and 7/25 mock phone. The replay declined high-risk approvals by design.
Playback timing, speech recognition errors and foreground/fixture mismatches
kept the live score below the target. Verified simple-run timings exclude
attempts which stopped, asked or failed. The 125-run replay precedes the
targeted Calculator host-frame and recovery checks.

Five reads of the same Calculator window measured 111 ms median for the
property-by-property tree, 42 ms for the UIA bulk index and 0.05 ms for the
warm index. The snapshots had 53, 54 and 54 rows respectively.

After matching Calculator's hosted window and reacquiring controls after a
layout change, three further dev-worker runs verified 84. Their wall times
were 1559, 532 and 488 ms. The real window capture showed 12 × 7 = 84.

## Cases

Every cell is p50/p95 in milliseconds, except the counts and LLM calls.
An em dash means the stage was unavailable. For a 5-sample cohort, the nearest
rank p95 is the maximum. Each command has one WAV trial.

| Case | Command | Tool evidence | Deadline | LLM calls | stt | queue | route | compile | plan_llm | observe | llm | tool | verify | first_action | first_verified | app_load | overhead | total |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | notepad kholo | 4/5 | 1 | 0/2 | 573/573 | 4/1055 | 0/0 | 0/0 | 0/6100 | 0/129 | 0/8752 | 2/6102 | 82/266 | 13/1060 | 412/1220 | 0/343 | 392/15596 | 735/15596 |
| 2 | notepad kholo aur usme hello likho | 4/5 | 1 | 0/3 | 572/572 | 1030/1158 | 0/0 | 0/0 | 0/9525 | 0/145 | 0/14838 | 301/1093 | 0/1 | 1046/1168 | 1408/2148 | 0/0 | 1476/15588 | 1476/15588 |
| 3 | calculator me 12 guna 7 karo | 0/5 | 5 | 4/5 | 437/437 | 803/881 | 0/1 | 0/0 | 14890/14908 | 91/454 | 14632/14906 | 0/512 | 0/277 | 9702/9702 | 10322/10322 | 0/339 | 15519/15889 | 15826/15889 |
| 4 | downloads folder kholo | 4/5 | 1 | 0/4 | 382/382 | 5/384 | 0/1 | 0/0 | 0/9784 | 0/218 | 0/14679 | 89/235 | 115/640 | 16/24 | 533/712 | 0/0 | 705/15389 | 705/15389 |
| 5 | youtube pe lofi gaana chalao | 1/5 | 3 | 0/4 | 478/478 | 481/846 | 0/0 | 0/0 | 0/14523 | 0/133 | 0/14848 | 10491/15005 | 0/15 | 622/852 | 11358/11358 | 2010/2188 | 13418/15498 | 15428/15498 |
| 6 | pause karo | 0/5 | 5 | 4/6 | 349/349 | 352/1168 | 0/0 | 0/0 | 10228/14864 | 225/379 | 13783/14727 | 0/1413 | 0/98 | 11881/11881 | 12936/12936 | 0/0 | 15363/16185 | 15363/16185 |
| 7 | agla gaana | 3/5 | 2 | 0/3 | 5831/5831 | 8/5833 | 0/1 | 0/0 | 0/9099 | 0/146 | 0/14429 | 5746/15001 | 0/0 | 18/594 | 5828/6339 | 0/0 | 6345/20853 | 6345/20853 |
| 8 | scroll down karo | 4/5 | 1 | 0/4 | 446/446 | 448/1184 | 1/14 | 0/0 | 0/9639 | 0/248 | 0/14645 | 1090/1201 | 0/85 | 828/1199 | 1863/2289 | 0/0 | 2150/15462 | 2150/15462 |
| 9 | edge me google kholo aur weather search karo | 0/5 | 5 | 4/4 | 526/526 | 184/1167 | 0/0 | 0/0 | 10433/11016 | 186/407 | 13910/14817 | 770/2325 | 0/2182 | 13996/14417 | — | 0/0 | 15189/16178 | 15189/16178 |
| 10 | notepad, calculator aur edge teeno ek saath kholo | 0/5 | 5 | 4/5 | 700/700 | 6/703 | 0/0 | 0/0 | 9657/10149 | 440/834 | 14237/14778 | 197/818 | 142/2238 | 12067/14437 | 14088/14776 | 0/470 | 15020/15722 | 15020/15722 |
| 11 | volume 30 kar do | 0/5 | 5 | 3/4 | 385/385 | 387/954 | 0/0 | 0/0 | 14907/14929 | 71/134 | 14903/14925 | 0/0 | 0/0 | — | — | 0/0 | 15408/15978 | 15408/15978 |
| 12 | screenshot bhejo | 4/5 | 1 | 2/6 | 366/366 | 4/368 | 0/0 | 0/0 | 0/9055 | 120/308 | 4588/13988 | 135/641 | 0/0 | 1252/4226 | — | 0/0 | 4894/15377 | 4894/15377 |
| 13 | is window ko minimize karo | 0/5 | 5 | 4/5 | 367/367 | 369/939 | 0/0 | 0/0 | 10938/13637 | 199/307 | 14779/14829 | 0/1 | 0/74 | — | — | 0/0 | 15392/15947 | 15392/15947 |
| 14 | notepad me likho meeting at 5 aur Documents me notes.txt save karo | 0/5 | 5 | 3/3 | 647/647 | 4/1107 | 0/0 | 0/0 | 14909/14930 | 81/134 | 14907/14928 | 0/0 | 0/0 | — | — | 0/0 | 15023/16117 | 15023/16117 |
| 15 | edge me naya tab kholo aur youtube.com kholo | 0/5 | 5 | 4/5 | 472/472 | 6/474 | 0/0 | 0/0 | 10391/12662 | 215/235 | 14637/14867 | 1/174 | 75/1135 | 12262/12262 | — | 0/0 | 15032/15487 | 15032/15487 |
| 16 | File Explorer me Documents kholo | 0/5 | 5 | 4/5 | 369/369 | 4/891 | 0/0 | 0/0 | 14513/14928 | 130/291 | 13591/14852 | 0/2 | 0/1055 | — | — | 0/0 | 15016/15907 | 15016/15907 |
| 17 | calculator kholo aur saath me youtube pe lofi chalao | 0/5 | 5 | 4/5 | 500/500 | 7/749 | 0/0 | 0/0 | 10194/10446 | 406/529 | 13901/13998 | 571/3674 | 93/286 | 12697/13846 | 13360/14436 | 339/475 | 14829/15448 | 15168/15760 |
| 18 | Save button dabao | 0/5 | 5 | 3/4 | 415/415 | 334/716 | 0/0 | 0/0 | 13319/14926 | 182/369 | 14784/14923 | 0/1 | 0/130 | 14922/14922 | 13959/13959 | 0/0 | 15351/15721 | 15351/15721 |
| 19 | File menu kholo aur Save As chuno | 0/5 | 5 | 4/5 | 462/462 | 6/465 | 0/0 | 0/0 | 10310/14932 | 144/244 | 14662/14918 | 0/0 | 0/81 | — | — | 0/0 | 15037/15482 | 15037/15482 |
| 20 | Start button dabao | 0/5 | 5 | 4/5 | 338/338 | 4/340 | 0/0 | 0/0 | 10592/14915 | 130/354 | 13442/14913 | 1/6 | 168/2912 | 14388/14388 | — | 0/0 | 15022/15345 | 15022/15345 |
| 21 | ye window band karo | 0/5 | 5 | 4/4 | 425/425 | 5/427 | 0/0 | 0/0 | 12797/14925 | 133/188 | 14831/14911 | 0/0 | 0/0 | — | — | 0/0 | 15022/15438 | 15022/15438 |
| 22 | wo button dabao jispe Settings likha hai | 0/5 | 4 | 3/5 | 404/404 | 5/406 | 0/0 | 0/0 | 9426/14923 | 192/317 | 13722/14708 | 0/1 | 63/1035 | — | — | 0/0 | 15022/15026 | 15022/15026 |
| 23 | scroll down 3 baar | 0/5 | 5 | 3/5 | 470/470 | 3/472 | 0/0 | 0/0 | 11161/14933 | 222/544 | 14520/14930 | 0/119 | 0/113 | — | — | 0/0 | 15013/15491 | 15013/15491 |
| 24 | edge ke teen dots wala menu kholo | 0/5 | 5 | 5/5 | 407/407 | 409/1112 | 0/0 | 0/0 | 11798/14914 | 129/481 | 13743/14841 | 0/4 | 0/1007 | — | — | 0/0 | 15424/16127 | 15424/16127 |
| 25 | notepad band karo bina save kiye | 0/5 | 5 | 3/5 | 405/405 | 9/407 | 0/0 | 0/0 | 14909/14923 | 81/290 | 14509/14917 | 0/1 | 0/129 | 13741/13741 | 13805/13805 | 0/0 | 15024/15424 | 15024/15424 |
