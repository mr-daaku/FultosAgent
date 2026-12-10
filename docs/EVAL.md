# FultosAgent command evaluation

## Offline command routing

The 67 golden commands cover the 25 benchmark requests, Hinglish and English
variants, exact text and search slots, explicit ordering, approvals, and
ambiguous references. Four cases replay structured compiler replies including
low confidence, a missing slot, and a confident reply that ignored negation.

W6 matched all 67 expected routes and decisions in pytest. This measures
routing and validation against controlled desktop context. It is separate
from the live action score below.

## Protected Windows evaluation

The W6 Telegram-handler run verified Google results, an explicit new YouTube
tab, Save As, Start, the Settings button and the Edge menu. It paused for
owner approval before saving a Documents file or discarding Notepad work.
Save asked for a control label on the test view. Close was initially checked
before the window closed; the executor now waits for a Windows event and
rechecks. The final replay reports outcomes for all channels.

Run python -m pytest -q tests/commands to replay the golden set. Run
python scripts/bench_commands.py --images for the protected Windows
benchmark. A /bad reply to a recent Telegram result saves a redacted trace
under data/feedback. Review the expected behavior and run
scripts/feedback_to_test.py TRACE --id CASE --expect ask or pass exact
JSON tool steps to convert it into a golden fixture.

## Final live replay

77 of 125 runs had matching tool evidence. Three reached the 15 s worker
cutoff. The 95% target is still open. The protected test declines file-save
and unsaved-work-discard approvals. Recognition of the synthetic Hinglish WAVs
often produced an ambiguous command. The recorder and Telegram traffic were
exercised through mock-phone WebSocket and the local Telegram handler.

Windows captures reviewed during the replay include Notepad with the requested
text, Downloads, Save As, the Start menu, Notepad Settings, the Edge menu and
YouTube with the playhead advanced. A targeted Calculator replay confirmed
84 on screen after matching the hosted Windows frame to its Calculator child.
Three repeat dev-worker runs passed after teaching the Calculator tool to
reacquire a changed control by its original AutomationId.
Physical phone, live Telegram delivery, PC microphone audio, the numbered
vision fallback and the optional Agent Desktop runtime still need live
coverage. Clarifications are delivered as text. Inline choice buttons for
general clarification remain open.

### Per-command stage timings

Median / p95 in milliseconds. Evidence and cutoff columns are counts.

| Case | Command | Tool evidence | Deadline | LLM calls | stt | queue | route | compile | plan_llm | observe | llm | tool | verify | first_action | first_verified | app_load | overhead | total |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | notepad kholo | 5/5 | 0 | 0/0 | 1618/1618 | 17/1621 | 0/3 | 0/0 | 0/0 | 0/0 | 0/0 | 4/389 | 156/270 | 31/1632 | 252/1723 | 0/308 | 259/1731 | 259/1731 |
| 2 | notepad kholo aur usme hello likho | 4/5 | 0 | 0/2 | 661/661 | 6/666 | 0/2 | 0/2314 | 0/0 | 0/0 | 0/1550 | 452/1029 | 0/0 | 19/30 | 696/1059 | 0/0 | 925/3000 | 925/3000 |
| 3 | calculator me 12 guna 7 karo | 0/5 | 0 | 0/2 | 490/490 | 3/493 | 0/1 | 0/1087 | 0/0 | 0/0 | 0/1087 | 1259/1817 | 0/66 | 13/14 | 1337/1831 | 315/638 | 1043/1678 | 1411/1838 |
| 4 | downloads folder kholo | 5/5 | 0 | 0/0 | 449/449 | 4/475 | 1/2 | 0/0 | 0/0 | 0/0 | 0/0 | 200/1300 | 121/181 | 19/508 | 422/1411 | 0/1220 | 360/870 | 439/1421 |
| 5 | youtube pe lofi gaana chalao | 1/5 | 2 | 0/2 | 480/480 | 7/483 | 0/1 | 0/1206 | 0/0 | 0/0 | 0/1206 | 11977/15003 | 0/2 | 25/1724 | 11298/11298 | 1604/2178 | 10599/13427 | 12039/15032 |
| 6 | pause karo | 2/5 | 0 | 0/2 | 685/685 | 5/689 | 0/1 | 0/1319 | 0/0 | 0/0 | 0/1318 | 1197/1977 | 0/1 | 36/66 | 1604/2001 | 0/0 | 2020/4420 | 2020/4420 |
| 7 | agla gaana | 3/5 | 0 | 0/1 | 334/334 | 10/338 | 0/1 | 0/782 | 0/0 | 0/0 | 0/781 | 4823/5725 | 0/1 | 21/49 | 5114/5749 | 0/0 | 4848/5777 | 4848/5777 |
| 8 | scroll down karo | 4/5 | 0 | 0/0 | 703/703 | 5/708 | 0/0 | 0/0 | 0/0 | 0/0 | 0/0 | 1210/1258 | 0/0 | 46/721 | 1292/1789 | 0/0 | 1285/1800 | 1285/1800 |
| 9 | edge me google kholo aur weather search karo | 4/5 | 0 | 0/2 | 750/750 | 8/760 | 0/2 | 0/1076 | 0/0 | 0/0 | 0/1076 | 2660/2678 | 151/474 | 20/46 | 2830/3102 | 2146/2204 | 692/1869 | 2836/3112 |
| 10 | notepad, calculator aur edge teeno ek saath kholo | 4/5 | 0 | 0/2 | 459/459 | 8/473 | 0/1 | 0/1651 | 0/0 | 0/0 | 0/1650 | 793/2165 | 495/778 | 108/402 | 381/1000 | 724/1295 | 807/2146 | 1537/2676 |
| 11 | volume 30 kar do | 5/5 | 0 | 0/0 | 488/488 | 20/494 | 0/0 | 0/0 | 0/0 | 0/0 | 0/0 | 84/144 | 0/0 | 81/514 | 172/559 | 0/0 | 185/564 | 185/564 |
| 12 | screenshot bhejo | 4/5 | 0 | 0/2 | 440/440 | 5/449 | 0/2 | 0/1104 | 0/0 | 0/0 | 0/1103 | 261/294 | 0/0 | 11/233 | 405/502 | 0/0 | 314/1583 | 314/1583 |
| 13 | is window ko minimize karo | 5/5 | 0 | 0/0 | 543/543 | 18/547 | 0/1 | 0/0 | 0/0 | 0/0 | 0/0 | 12/72 | 213/283 | 40/564 | 381/708 | 0/0 | 392/714 | 392/714 |
| 14 | notepad me likho meeting at 5 aur Documents me notes.txt save karo | 0/5 | 0 | 0/2 | 498/498 | 14/502 | 0/1 | 0/2013 | 0/0 | 0/0 | 0/2012 | 0/0 | 0/0 | — | — | 0/0 | 53/2536 | 53/2536 |
| 15 | edge me naya tab kholo aur youtube.com kholo | 4/5 | 0 | 0/2 | 444/444 | 8/450 | 0/2 | 0/2215 | 0/0 | 0/0 | 0/2215 | 11/123 | 618/3470 | 48/102 | 737/3773 | 0/0 | 916/3782 | 916/3782 |
| 16 | File Explorer me Documents kholo | 5/5 | 0 | 0/0 | 439/439 | 119/443 | 1/1 | 0/0 | 0/0 | 0/0 | 0/0 | 1020/2311 | 295/310 | 314/465 | 1615/2625 | 0/1707 | 955/1958 | 1623/2662 |
| 17 | calculator kholo aur saath me youtube pe lofi chalao | 2/5 | 1 | 0/2 | 466/466 | 10/477 | 1/5 | 0/1133 | 0/0 | 0/0 | 0/1132 | 10328/14647 | 197/245 | 67/168 | 944/1372 | 734/5490 | 8759/9905 | 10639/15021 |
| 18 | Save button dabao | 0/5 | 0 | 0/2 | 381/381 | 6/385 | 0/1 | 0/1101 | 0/0 | 0/0 | 0/1101 | 124/242 | 111/187 | 47/95 | — | 0/0 | 357/1505 | 357/1505 |
| 19 | File menu kholo aur Save As chuno | 3/5 | 0 | 0/2 | 531/531 | 6/536 | 0/1 | 0/1949 | 0/0 | 0/0 | 0/1949 | 2427/2493 | 1/145 | 33/50 | 980/1115 | 0/0 | 2511/2678 | 2511/2678 |
| 20 | Start button dabao | 4/5 | 0 | 0/2 | 519/519 | 4/524 | 0/1 | 0/1384 | 0/0 | 0/0 | 0/1383 | 710/730 | 0/1 | 15/44 | 737/754 | 0/0 | 861/1931 | 861/1931 |
| 21 | ye window band karo | 2/5 | 0 | 0/2 | 438/438 | 4/441 | 0/1 | 0/1382 | 0/0 | 0/0 | 0/1380 | 0/4 | 112/206 | 55/88 | 270/288 | 0/0 | 258/1845 | 258/1845 |
| 22 | wo button dabao jispe Settings likha hai | 3/5 | 0 | 0/2 | 480/480 | 5/490 | 0/4 | 0/1083 | 0/0 | 0/0 | 0/1082 | 960/1047 | 0/121 | 41/55 | 1035/1075 | 0/0 | 1051/1607 | 1051/1607 |
| 23 | scroll down 3 baar | 4/5 | 0 | 0/2 | 392/392 | 6/398 | 0/2 | 0/1131 | 0/0 | 0/0 | 0/1130 | 1324/1402 | 0/2 | 26/31 | 1361/1428 | 0/0 | 1383/1559 | 1383/1559 |
| 24 | edge ke teen dots wala menu kholo | 4/5 | 0 | 0/2 | 531/531 | 16/536 | 0/2 | 0/1131 | 0/0 | 0/0 | 0/1130 | 1410/2742 | 0/0 | 28/79 | 1461/2821 | 0/0 | 1492/2831 | 1492/2831 |
| 25 | notepad band karo bina save kiye | 0/5 | 0 | 0/2 | 523/523 | 13/533 | 0/4 | 0/2313 | 0/0 | 0/0 | 0/2312 | 0/0 | 0/0 | — | — | 0/0 | 75/2889 | 75/2889 |
